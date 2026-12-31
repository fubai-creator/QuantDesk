"""V3.7 regression tests: super admin, permission matrix, account/login caps and 300-bar K-line.

Contract: ``build/v37_contract.md`` (QuantDesk 3.7.0). This regression suite is
maintained against the current release, so schema/version checks track the
current schema (11 since V3.8) instead of pinning the V3.7 patch version.

Isolation rules for this file
-----------------------------
* Every test runs against a private ``tmp_path`` DB and temp data directory;
  ``QUANTDESK_DATA_DIR`` plus every module-level data path is redirected.
* The FastAPI app is driven with ``TestClient``; background market/automation
  workers are replaced by no-ops, ``QuantService.refresh`` and the simulation
  market loader are booby-trapped, and ``network_info``/``llm_status`` are stubbed.
* K-line tests never touch the network: ``fetch_kline`` is exercised against a
  fake ``requests.get``; ``get_kline`` cache tests use synthetic rows; service
  and API tests monkeypatch ``get_kline`` and the market-cache snapshot.
* No test sleeps, uses real time for expiry, or reads real ``data/quant`` files.

Some assertions intentionally spell out the user-visible Chinese messages from
the contract (super-admin protection, "only super admin" errors, account and
session caps); they are grouped as module constants below.
"""

from __future__ import annotations

import inspect
import json
import os
import re
import sqlite3
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
import pandas as pd
from fastapi.testclient import TestClient

from quantdesk import __version__
from quantdesk import auth
from quantdesk import config as config_module
from quantdesk import db
from quantdesk import deep as deep_engine
from quantdesk import llm as llm_module
from quantdesk import main as main_module
from quantdesk import market as market_module
from quantdesk import service as service_module
from quantdesk import simulation as simulation_module
from quantdesk.config import DEFAULT_SETTINGS
from quantdesk.service import QuantService, clean_settings

SHANGHAI = timezone(timedelta(hours=8))
PWD = "V37!SuperPass#2026"
PWD2 = "V37!NewPass#2027"
PWD3 = "V37!ThirdPass#2028"

# Contract messages (build/v37_contract.md §1.2 / §1.3).
MSG_SUPER_DELETE = "超级管理员账号受保护，不能删除。"
MSG_SUPER_DEMOTE_DISABLE = "超级管理员账号受保护，不能停用或降级。"
MSG_ONLY_SUPER_MANAGE = "只有超级管理员可以管理管理员账号。"
MSG_ONLY_SUPER_CREATE = "只有超级管理员可以创建或设置管理员账号。"
MSG_ONLY_SUPER_SETTINGS = "只有超级管理员可以修改系统设置。"

EXPECTED_SCHEMA = 14  # V3.10 open-bridge tables; the V3.7 behaviours below still apply on top of it
DEFAULT_MAX_USERS = 20
DEFAULT_MAX_SESSIONS = 3

BAR_KEYS = {"date", "open", "high", "low", "close", "volume"}
HISTORY_SOURCE_300 = ("近300个交易日", "约1年以上")


def _max_users_msg(limit: int) -> str:
    return f"账号数量已达上限（{limit} 个），请联系超级管理员在管理后台“系统设置”中调高上限。"


def _max_sessions_msg(limit: int) -> str:
    return (
        f"该账号最多同时在 {limit} 台设备登录，当前已达上限。"
        "请先在“我的 → 登录设备”中退出其他设备，或联系管理员在管理后台撤销会话。"
    )


REPO_ROOT = Path(__file__).resolve().parents[1]


def _run_script(script: str, *args: str) -> subprocess.CompletedProcess:
    """Runs a repository script exactly like a user would: ``python scripts/<script> ...`` from the repo root.

    PYTHONPATH is deliberately removed so the script itself must make ``quantdesk`` importable;
    ``--data-dir`` must be honoured by the script rather than inherited from this test's env.
    """

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("PYTHONPATH", None)
    env.pop("QUANTDESK_DATA_DIR", None)
    env.pop("QUANTDESK_NEW_PASSWORD", None)
    return subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / script), *args],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
    )


# ---------------------------------------------------------------------------
# Fixtures: temp DB/data paths, offline TestClient, auth/API helpers
# ---------------------------------------------------------------------------
def _llm_stub() -> dict:
    return {"provider": "test", "model": "stub-model", "model_display": "Stub Model", "connected": False}


@pytest.fixture()
def v37_env(tmp_path, monkeypatch):
    """Private DB + data dirs; every config/service/market path points into tmp_path."""

    data_dir = tmp_path / "quant_data"
    data_dir.mkdir()
    history_dir = data_dir / "history"
    history_dir.mkdir()
    db_path = data_dir / "quantdesk.db"
    monkeypatch.setenv("QUANTDESK_DATA_DIR", str(data_dir))

    paths = {
        "DATA_DIR": data_dir,
        "DB_PATH": db_path,
        "SETTINGS_PATH": data_dir / "settings.json",
        "MARKET_CACHE_PATH": data_dir / "market_cache.json",
        "AI_CACHE_PATH": data_dir / "ai_latest.json",
        "LLM_CONFIG_PATH": data_dir / "llm_config.json",
        "STOCK_CACHE_DIR": history_dir,
    }
    for name, value in paths.items():
        monkeypatch.setattr(config_module, name, value)

    monkeypatch.setattr(db, "DB_PATH", db_path)
    monkeypatch.setattr(service_module, "AI_CACHE_PATH", paths["AI_CACHE_PATH"])
    monkeypatch.setattr(service_module, "MARKET_CACHE_PATH", paths["MARKET_CACHE_PATH"])
    monkeypatch.setattr(service_module, "SETTINGS_PATH", paths["SETTINGS_PATH"])
    monkeypatch.setattr(service_module, "llm_status", _llm_stub)
    monkeypatch.setattr(market_module, "STOCK_CACHE_DIR", history_dir)
    monkeypatch.setattr(market_module, "FULL_SNAPSHOT_PATH", data_dir / "full_market_snapshot.json")
    monkeypatch.setattr(llm_module, "LLM_CONFIG_PATH", paths["LLM_CONFIG_PATH"])
    monkeypatch.setattr(main_module, "DATA_DIR", data_dir)

    db.init_db()
    return SimpleNamespace(
        tmp_path=tmp_path,
        data_dir=data_dir,
        history_dir=history_dir,
        db_path=db_path,
        settings_path=paths["SETTINGS_PATH"],
        ai_cache=paths["AI_CACHE_PATH"],
        market_cache=paths["MARKET_CACHE_PATH"],
        llm=_llm_stub,
    )


def _noop_worker(stop_event) -> None:  # noqa: ARG001 - lifespan worker signature
    return None


@pytest.fixture()
def api_env(v37_env, monkeypatch):
    """Offline ``TestClient`` bound to the private DB; no live network or worker threads."""

    monkeypatch.setattr(
        main_module,
        "network_info",
        lambda: {
            "bind_host": "127.0.0.1",
            "port": 8765,
            "lan_enabled": False,
            "local_url": "http://127.0.0.1:8765",
            "lan_urls": ["http://192.168.1.50:8765"],
            "public_url": None,
            "auth_required": False,
            "tunnel": None,
            "notice": "unit-test stub",
        },
    )
    monkeypatch.setattr(main_module, "llm_status", v37_env.llm)
    monkeypatch.setattr(main_module, "_bg_worker", _noop_worker)
    monkeypatch.setattr(main_module, "_automation_worker", _noop_worker)
    monkeypatch.setattr(main_module, "_sim_review_worker", _noop_worker)

    def _forbidden_refresh(self, *, force: bool = False):  # noqa: ARG001
        raise AssertionError("QuantService.refresh must not be called by V3.7 auth/limit tests")

    def _forbidden_market_load():
        raise AssertionError("simulation._features_for_simulation must not be called by V3.7 auth/limit tests")

    monkeypatch.setattr(service_module.QuantService, "refresh", _forbidden_refresh)
    monkeypatch.setattr(simulation_module, "_features_for_simulation", _forbidden_market_load)
    monkeypatch.setattr(service_module, "_SERVICE", None)
    monkeypatch.delenv("QUANTDESK_ACCESS_TOKEN", raising=False)
    main_module._AUTH_THROTTLE.clear()
    with TestClient(main_module.app) as client:
        yield SimpleNamespace(client=client, env=v37_env)
    main_module._AUTH_THROTTLE.clear()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in str(version).split(".") if part.isdigit())


def _request(client: TestClient, method: str, path: str, headers: dict | None = None, payload: dict | None = None):
    kwargs: dict = {"headers": headers or {}}
    if payload is not None:
        kwargs["json"] = payload
    return client.request(method, path, **kwargs)


def _register_api(client: TestClient, username: str, password: str = PWD, display_name: str | None = None, headers: dict | None = None):
    payload: dict = {"username": username, "password": password}
    if display_name is not None:
        payload["display_name"] = display_name
    resp = client.post("/api/auth/register", json=payload, headers=headers or {})
    assert resp.status_code == 200, f"register {username!r} failed: {resp.status_code} {resp.text}"
    data = resp.json()
    assert isinstance(data["user"].get("is_super"), bool), data["user"]
    return data["user"], data["token"]


def _login_api(client: TestClient, username: str, password: str = PWD, headers: dict | None = None):
    resp = client.post("/api/auth/login", json={"username": username, "password": password}, headers=headers or {})
    assert resp.status_code == 200, f"login {username!r} failed: {resp.status_code} {resp.text}"
    data = resp.json()
    assert isinstance(data["user"].get("is_super"), bool), data["user"]
    return data["user"], data["token"]


def _create_account(client: TestClient, headers: dict, username: str, *, role: str = "user", password: str = PWD, display_name: str | None = None):
    payload: dict = {"username": username, "password": password, "role": role}
    if display_name is not None:
        payload["display_name"] = display_name
    return client.post("/api/admin/users", headers=headers, json=payload)


def _sid(token: str) -> str:
    info = auth.get_session_user(token)
    assert info is not None, "expected a valid session token"
    return info["session"]["id"]


def _count(sql: str, params: tuple = ()) -> int:
    with db.read_conn() as conn:
        return int(conn.execute(sql, params).fetchone()[0])


def _setup_roles(client: TestClient) -> SimpleNamespace:
    """Bootstraps super admin ``root``, a regular admin ``admin2`` and a member ``member``."""

    resp = client.post("/api/auth/register", json={"username": "root", "password": PWD, "display_name": "Root"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    root, root_token = data["user"], data["token"]
    assert data["setup"] is True and root["role"] == "admin" and root["is_super"] is True
    root_headers = _bearer(root_token)

    resp = _create_account(client, root_headers, "admin2", role="admin", display_name="Admin Two")
    assert resp.status_code == 200, resp.text
    admin2 = resp.json()["user"]
    assert admin2["role"] == "admin" and admin2["is_super"] is False and admin2["status"] == "active"
    admin2_user, admin2_token = _login_api(client, "admin2", PWD)
    assert admin2_user["id"] == admin2["id"] and admin2_user["is_super"] is False

    resp = _create_account(client, root_headers, "member", role="user", display_name="Member")
    assert resp.status_code == 200, resp.text
    member = resp.json()["user"]
    assert member["role"] == "user" and member["is_super"] is False
    member_user, member_token = _login_api(client, "member", PWD)
    assert member_user["id"] == member["id"]

    return SimpleNamespace(
        root=root,
        root_token=root_token,
        root_headers=root_headers,
        admin2=admin2,
        admin2_token=admin2_token,
        admin2_headers=_bearer(admin2_token),
        member=member,
        member_token=member_token,
        member_headers=_bearer(member_token),
    )


# ---------------------------------------------------------------------------
# Schema v11 / schema-v9 migration helpers
# ---------------------------------------------------------------------------
SCHEMA9_STUB_SQL = """
CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);
INSERT INTO schema_migrations(version, applied_at) VALUES (9, '2026-12-20T10:00:00+08:00');
-- V3.6 users table: identical to schema 9, i.e. WITHOUT super_admin.
CREATE TABLE users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('admin','user')),
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','disabled')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_login_at TEXT,
    created_by TEXT
);
CREATE UNIQUE INDEX idx_users_username_lower ON users(lower(username));
CREATE TABLE system_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def _schema9_user(
    uid: str,
    username: str,
    role: str,
    status: str,
    created_at: str,
    password_hash: str,
    *,
    display_name: str | None = None,
) -> tuple:
    return (
        uid,
        username,
        display_name or username,
        password_hash,
        role,
        status,
        created_at,
        created_at,
        None,
        None,
    )


def _build_schema9_db(path: Path, users: list[tuple], *, allow_registration: str = "1") -> None:
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript(SCHEMA9_STUB_SQL)
        conn.executemany(
            "INSERT INTO users(id,username,display_name,password_hash,role,status,created_at,updated_at,last_login_at,created_by) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            users,
        )
        conn.execute(
            "INSERT OR REPLACE INTO system_settings(key,value,updated_at) VALUES ('allow_registration',?,?)",
            (allow_registration, "2026-12-20T10:00:00+08:00"),
        )
        conn.commit()
    finally:
        conn.close()


def _replace_db_with_schema9(db_path: Path, users: list[tuple], *, allow_registration: str = "1") -> None:
    """Replaces an already-initialised temp DB with a genuine schema-v9 DB, then runs init_db()."""

    for suffix in ("", "-wal", "-shm"):
        Path(str(db_path) + suffix).unlink(missing_ok=True)
    _build_schema9_db(db_path, users, allow_registration=allow_registration)
    db.init_db()


# ---------------------------------------------------------------------------
# Synthetic K-line rows
# ---------------------------------------------------------------------------
def _synthetic_rows(n: int, *, start: date = date(2025, 8, 1)) -> list[list]:
    """``n`` ascending weekday bars in the [date, open, close, high, low, volume] shape."""

    rows: list[list] = []
    day = start
    while len(rows) < n:
        if day.weekday() < 5:
            i = len(rows)
            base = 10.0 + i * 0.01
            rows.append(
                [
                    day.isoformat(),
                    round(base, 3),
                    round(base + 0.05, 3),
                    round(base + 0.15, 3),
                    round(base - 0.10, 3),
                    float(100_000 + i * 1_000),
                ]
            )
        day += timedelta(days=1)
    return rows


def _fake_stock_cache() -> dict:
    """Minimal market-cache snapshot: two stocks already in ``universe`` + ``advanced``.

    Keeping both symbols in ``advanced`` makes ``get_stock_detail`` skip on-demand
    deep enrichment (which could otherwise fetch external data).
    """

    return {
        "universe": [
            {"symbol": "sh600000", "asset_class": "stock", "code": "600000", "name": "样本一", "board": "主板", "eligible": True, "price": 10.0},
            {"symbol": "sz301999", "asset_class": "stock", "code": "301999", "name": "新股样本", "board": "创业板", "eligible": True, "price": 20.0},
        ],
        "advanced": [
            {"symbol": "sh600000", "asset_class": "stock", "code": "600000", "name": "样本一", "board": "主板", "eligible": True, "price": 10.0},
            {"symbol": "sz301999", "asset_class": "stock", "code": "301999", "name": "新股样本", "board": "创业板", "eligible": True, "price": 20.0},
        ],
    }


# ===========================================================================
# 1. Current schema (v11 since V3.8), bootstrap super admin, public is_super
# ===========================================================================
def test_fresh_schema_v11_bootstrap_is_super_admin_and_status_defaults(v37_env):
    assert _version_tuple(__version__) >= (3, 7, 0)
    assert db.SCHEMA_VERSION >= EXPECTED_SCHEMA

    with db.read_conn() as conn:
        user_columns = {r["name"]: dict(r) for r in conn.execute("PRAGMA table_info(users)").fetchall()}
        versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
    assert "super_admin" in user_columns, "schema v10+ must add users.super_admin"
    column = user_columns["super_admin"]
    assert column["type"].upper() == "INTEGER" and column["notnull"] == 1 and str(column["dflt_value"]) == "0"
    assert EXPECTED_SCHEMA in versions and db.SCHEMA_VERSION in versions

    status = auth.auth_status()
    assert status["needs_setup"] is True and status["has_users"] is False and status["user_count"] == 0
    assert status["allow_registration"] is True
    assert status["max_users"] == DEFAULT_MAX_USERS
    assert status["max_sessions_per_user"] == DEFAULT_MAX_SESSIONS
    assert status["registration_full"] is False

    root, bootstrap = auth.register_user("root", PWD, "Root")
    assert bootstrap is True
    assert root["role"] == "admin" and root["is_super"] is True and root["status"] == "active"
    with db.read_conn() as conn:
        row = conn.execute("SELECT role, status, super_admin FROM users WHERE id=?", (root["id"],)).fetchone()
    assert row["role"] == "admin" and row["status"] == "active" and row["super_admin"] == 1

    # get_session_user feeds /api/auth/me, so it must carry is_super too.
    token, _session = auth.create_session(root["id"])
    info = auth.get_session_user(token)
    assert info is not None and info["user"]["is_super"] is True and info["user"]["role"] == "admin"

    alice, alice_bootstrap = auth.register_user("alice", PWD)
    assert alice_bootstrap is False and alice["role"] == "user" and alice["is_super"] is False
    admin2, admin2_bootstrap = auth.register_user("admin2", PWD, role="admin", created_by=root["id"])
    assert admin2_bootstrap is False and admin2["role"] == "admin" and admin2["is_super"] is False

    assert auth.get_user(alice["id"])["is_super"] is False
    assert auth.get_user(admin2["id"])["is_super"] is False
    flags = {u["username"]: u["is_super"] for u in auth.list_users()}
    assert flags == {"root": True, "alice": False, "admin2": False}
    assert _count("SELECT COUNT(*) FROM users WHERE super_admin=1") == 1

    status = auth.auth_status()
    assert status["user_count"] == 3 and status["registration_full"] is False
    assert status["max_users"] == DEFAULT_MAX_USERS and status["max_sessions_per_user"] == DEFAULT_MAX_SESSIONS


def test_schema9_migration_promotes_earliest_active_admin_to_super(v37_env, tmp_path, monkeypatch):
    pw_hash = auth._hash_password(PWD)
    legacy_db = tmp_path / "legacy_schema9.db"
    # Insert in creation order, mimicking a real V3.6 DB. Disabled admins/older members must be skipped;
    # the earliest *active* admin is admin2 (admin3 is active too but created later).
    users = [
        _schema9_user("usr_old_disabled_admin", "oldadmin", "admin", "disabled", "2025-01-01T08:00:00+08:00", pw_hash),
        _schema9_user("usr_earliest_member", "member", "user", "active", "2024-01-01T08:00:00+08:00", pw_hash),
        _schema9_user("usr_second_disabled_admin", "oldadmin2", "admin", "disabled", "2025-06-01T08:00:00+08:00", pw_hash),
        _schema9_user("usr_super_candidate", "admin2", "admin", "active", "2026-01-01T08:00:00+08:00", pw_hash),
        _schema9_user("usr_later_admin", "admin3", "admin", "active", "2026-02-01T08:00:00+08:00", pw_hash),
    ]
    _build_schema9_db(legacy_db, users, allow_registration="0")

    raw = sqlite3.connect(str(legacy_db))
    try:
        old_columns = {row[1] for row in raw.execute("PRAGMA table_info(users)").fetchall()}
    finally:
        raw.close()
    assert "super_admin" not in old_columns, "fixture must start from a genuine schema-v9 users table"

    monkeypatch.setattr(db, "DB_PATH", legacy_db)
    db.init_db()

    with db.read_conn() as conn:
        columns = {r["name"]: dict(r) for r in conn.execute("PRAGMA table_info(users)").fetchall()}
        rows = conn.execute("SELECT id, username, role, status, super_admin FROM users ORDER BY created_at ASC, rowid ASC").fetchall()
        versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
    assert "super_admin" in columns and columns["super_admin"]["notnull"] == 1 and str(columns["super_admin"]["dflt_value"]) == "0"

    flags = {r["id"]: r["super_admin"] for r in rows}
    assert flags == {
        "usr_old_disabled_admin": 0,
        "usr_earliest_member": 0,
        "usr_second_disabled_admin": 0,
        "usr_super_candidate": 1,
        "usr_later_admin": 0,
    }, [dict(r) for r in rows]
    assert sum(flags.values()) == 1
    assert EXPECTED_SCHEMA in versions and 9 in versions

    super_user = auth.get_user("usr_super_candidate")
    assert super_user is not None and super_user["is_super"] is True and super_user["role"] == "admin" and super_user["status"] == "active"
    for uid in ("usr_old_disabled_admin", "usr_second_disabled_admin", "usr_later_admin", "usr_earliest_member"):
        assert auth.get_user(uid)["is_super"] is False, uid
    assert auth.authenticate("admin2", PWD)["is_super"] is True
    assert auth.authenticate("admin3", PWD)["is_super"] is False

    # Existing V3.6 settings survive the migration; new limits fall back to defaults.
    assert auth.allow_registration() is False
    status = auth.auth_status()
    assert status["needs_setup"] is False and status["user_count"] == 5
    assert status["max_users"] == DEFAULT_MAX_USERS and status["max_sessions_per_user"] == DEFAULT_MAX_SESSIONS
    assert status["registration_full"] is False

    # Idempotent: running init_db() again keeps exactly the same super admin.
    db.init_db()
    assert _count("SELECT COUNT(*) FROM users WHERE super_admin=1") == 1
    assert _count("SELECT COUNT(*) FROM users WHERE super_admin=1 AND role='admin' AND status='active'") == 1
    assert auth.get_user("usr_super_candidate")["is_super"] is True


def test_schema9_migration_is_visible_through_auth_api(api_env):
    client = api_env.client
    pw_hash = auth._hash_password(PWD)
    users = [
        _schema9_user("usr_old_admin", "oldadmin", "admin", "disabled", "2025-01-01T08:00:00+08:00", pw_hash),
        _schema9_user("usr_migrated_super", "admin2", "admin", "active", "2026-01-01T08:00:00+08:00", pw_hash, display_name="Migrated Super"),
        _schema9_user("usr_migrated_admin", "admin3", "admin", "active", "2026-02-01T08:00:00+08:00", pw_hash, display_name="Migrated Admin"),
        _schema9_user("usr_migrated_member", "member", "user", "active", "2024-01-01T08:00:00+08:00", pw_hash),
    ]
    _replace_db_with_schema9(api_env.env.db_path, users)

    status = client.get("/api/auth/status")
    assert status.status_code == 200
    status_body = status.json()
    assert status_body["needs_setup"] is False and status_body["user_count"] == 4
    assert status_body["max_users"] == DEFAULT_MAX_USERS and status_body["max_sessions_per_user"] == DEFAULT_MAX_SESSIONS
    assert status_body["version"] == __version__ and status_body["schema"] == db.SCHEMA_VERSION >= EXPECTED_SCHEMA

    # The migrated super admin logs in normally and is flagged is_super in login + me.
    super_user, super_token = _login_api(client, "admin2", PWD)
    assert super_user["id"] == "usr_migrated_super" and super_user["role"] == "admin" and super_user["is_super"] is True
    me = client.get("/api/auth/me", headers=_bearer(super_token)).json()
    assert me["user"]["is_super"] is True and me["user"]["display_name"] == "Migrated Super"
    assert me["limits"] == {"max_users": DEFAULT_MAX_USERS, "max_sessions_per_user": DEFAULT_MAX_SESSIONS}

    # The other active admin is a regular admin: can view, cannot edit settings or manage the super admin.
    other_user, other_token = _login_api(client, "admin3", PWD)
    assert other_user["is_super"] is False
    other_headers = _bearer(other_token)
    settings = client.get("/api/admin/settings", headers=other_headers)
    assert settings.status_code == 200 and settings.json()["can_edit"] is False
    assert client.patch("/api/admin/settings", headers=other_headers, json={"max_users": 30}).status_code == 403
    assert client.patch("/api/admin/users/usr_migrated_super", headers=other_headers, json={"role": "user"}).status_code == 403

    overview = client.get("/api/admin/overview", headers=_bearer(super_token)).json()
    assert overview["viewer"]["is_super"] is True and overview["stats"]["super_admins"] == 1
    assert {u["username"]: u["is_super"] for u in overview["users"]} == {
        "admin2": True,
        "admin3": False,
        "oldadmin": False,
        "member": False,
    }

    # Self-protection works for the migrated super admin through the API too.
    resp = client.patch("/api/admin/users/usr_migrated_super", headers=_bearer(super_token), json={"role": "user"})
    assert resp.status_code == 403 and resp.json()["detail"] == MSG_SUPER_DEMOTE_DISABLE
    resp = client.delete("/api/admin/users/usr_migrated_super", headers=_bearer(super_token))
    assert resp.status_code == 403 and resp.json()["detail"] == MSG_SUPER_DELETE


def test_schema9_migration_with_no_users_defers_super_creation_to_bootstrap(api_env):
    client = api_env.client
    _replace_db_with_schema9(api_env.env.db_path, [])  # genuine empty v9 DB (e.g. upgraded before first setup)

    status = client.get("/api/auth/status")
    assert status.status_code == 200
    body = status.json()
    assert body["needs_setup"] is True and body["has_users"] is False and body["user_count"] == 0
    assert body["schema"] == db.SCHEMA_VERSION >= EXPECTED_SCHEMA
    assert body["max_users"] == DEFAULT_MAX_USERS and body["max_sessions_per_user"] == DEFAULT_MAX_SESSIONS
    assert _count("SELECT COUNT(*) FROM users") == 0
    assert _count("SELECT COUNT(*) FROM users WHERE super_admin=1") == 0  # no phantom super admin is invented

    # Setup then bootstraps the one and only protected super admin.
    resp = client.post("/api/auth/register", json={"username": "root", "password": PWD})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["setup"] is True and data["user"]["role"] == "admin" and data["user"]["is_super"] is True
    assert auth.count_users() == 1 and auth.overview_counts()["super_admins"] == 1
    me = client.get("/api/auth/me", headers=_bearer(data["token"]))
    assert me.status_code == 200 and me.json()["user"]["is_super"] is True


def test_schema9_migration_recovers_earliest_admin_when_all_admins_are_disabled(v37_env, tmp_path, monkeypatch):
    """The upgrade must always leave at least one active super admin, even from an all-disabled-admin v9 DB."""

    pw_hash = auth._hash_password(PWD)
    legacy_db = tmp_path / "legacy_schema9_no_active_admin.db"
    users = [
        _schema9_user("usr_disabled_admin_a", "oldadmin", "admin", "disabled", "2025-01-01T08:00:00+08:00", pw_hash),
        _schema9_user("usr_member", "member", "user", "active", "2024-01-01T08:00:00+08:00", pw_hash),
        _schema9_user("usr_disabled_admin_b", "oldadmin2", "admin", "disabled", "2025-06-01T08:00:00+08:00", pw_hash),
    ]
    _build_schema9_db(legacy_db, users)
    monkeypatch.setattr(db, "DB_PATH", legacy_db)
    db.init_db()

    with db.read_conn() as conn:
        rows = {r["id"]: dict(r) for r in conn.execute("SELECT id, role, status, super_admin FROM users").fetchall()}
    # No active admin existed: the earliest administrator is re-enabled and protected; normal members are untouched.
    assert rows["usr_disabled_admin_a"] == {"id": "usr_disabled_admin_a", "role": "admin", "status": "active", "super_admin": 1}
    assert rows["usr_disabled_admin_b"]["super_admin"] == 0 and rows["usr_disabled_admin_b"]["status"] == "disabled"
    assert rows["usr_member"]["role"] == "user" and rows["usr_member"]["status"] == "active" and rows["usr_member"]["super_admin"] == 0
    assert _count("SELECT COUNT(*) FROM users WHERE super_admin=1 AND role='admin' AND status='active'") == 1

    super_user = auth.get_user("usr_disabled_admin_a")
    assert super_user["is_super"] is True and super_user["status"] == "active" and super_user["role"] == "admin"
    assert auth.authenticate("oldadmin", PWD)["is_super"] is True

    # Idempotent: a second upgrade pass keeps the recovered super admin rather than moving the flag.
    db.init_db()
    assert auth.get_user("usr_disabled_admin_a")["is_super"] is True
    assert auth.get_user("usr_disabled_admin_b")["is_super"] is False
    assert auth.get_user("usr_member")["is_super"] is False
    assert _count("SELECT COUNT(*) FROM users WHERE super_admin=1") == 1


# ===========================================================================
# 2. Super-admin protection and the admin permission matrix
# ===========================================================================
def test_super_admin_is_protected_from_delete_disable_demote_by_anyone(api_env):
    client = api_env.client
    h = _setup_roles(client)
    root_id = h.root["id"]
    root_sid = _sid(h.root_token)

    # --- the super admin cannot demote/disable/delete itself (protected message), nor PATCH its own password ---
    for payload in ({"role": "user"}, {"status": "disabled"}):
        resp = client.patch(f"/api/admin/users/{root_id}", headers=h.root_headers, json=payload)
        assert resp.status_code == 403, (payload, resp.status_code, resp.text)
        assert resp.json()["detail"] == MSG_SUPER_DEMOTE_DISABLE, (payload, resp.text)
    resp = client.delete(f"/api/admin/users/{root_id}", headers=h.root_headers)
    assert resp.status_code == 403 and resp.json()["detail"] == MSG_SUPER_DELETE
    resp = client.patch(f"/api/admin/users/{root_id}", headers=h.root_headers, json={"password": PWD2})
    assert resp.status_code == 403  # self-service change-password is the only way to change one's own password
    assert auth.authenticate("root", PWD)["id"] == root_id

    # Editing one's own display name is allowed.
    resp = client.patch(f"/api/admin/users/{root_id}", headers=h.root_headers, json={"display_name": "Root Super"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["user"]["display_name"] == "Root Super" and resp.json()["user"]["is_super"] is True

    # --- a regular admin can neither edit/delete the super admin nor revoke its sessions ---
    attacks = [
        ("PATCH", f"/api/admin/users/{root_id}", {"role": "user"}, MSG_SUPER_DEMOTE_DISABLE),
        ("PATCH", f"/api/admin/users/{root_id}", {"status": "disabled"}, MSG_SUPER_DEMOTE_DISABLE),
        ("PATCH", f"/api/admin/users/{root_id}", {"password": PWD2}, MSG_ONLY_SUPER_MANAGE),
        ("DELETE", f"/api/admin/users/{root_id}", None, MSG_SUPER_DELETE),
        ("POST", f"/api/admin/users/{root_id}/revoke-sessions", None, MSG_ONLY_SUPER_MANAGE),
        ("DELETE", f"/api/admin/sessions/{root_sid}", None, MSG_ONLY_SUPER_MANAGE),
    ]
    for method, path, payload, expected_detail in attacks:
        resp = _request(client, method, path, h.admin2_headers, payload)
        assert resp.status_code == 403, (method, path, resp.status_code, resp.text)
        assert resp.json()["detail"] == expected_detail, (method, path, resp.text)

    # A regular member is stopped earlier at the admin gate.
    assert _request(client, "PATCH", f"/api/admin/users/{root_id}", h.member_headers, {"role": "user"}).status_code == 403
    assert _request(client, "DELETE", f"/api/admin/users/{root_id}", h.member_headers).status_code == 403

    # --- nothing changed: super still active/super, password/session intact, exactly one super admin ---
    me = client.get("/api/auth/me", headers=h.root_headers)
    assert me.status_code == 200
    me_body = me.json()
    assert me_body["user"]["id"] == root_id
    assert me_body["user"]["role"] == "admin" and me_body["user"]["is_super"] is True and me_body["user"]["status"] == "active"
    assert client.get("/api/auth/me", headers=h.admin2_headers).status_code == 200  # the attacker's session is still valid
    assert client.get("/api/auth/me", headers=h.member_headers).status_code == 200
    assert auth.authenticate("root", PWD)["is_super"] is True
    assert client.post("/api/auth/login", json={"username": "root", "password": PWD}).status_code == 200
    assert _count("SELECT COUNT(*) FROM users WHERE super_admin=1") == 1
    assert _count("SELECT COUNT(*) FROM users WHERE super_admin=1 AND role='admin' AND status='active'") == 1


def test_regular_admin_cannot_create_or_promote_admins(api_env):
    client = api_env.client
    h = _setup_roles(client)
    before = auth.count_users()

    # Creating an admin account is super-only.
    resp = _create_account(client, h.admin2_headers, "newadmin", role="admin", display_name="New Admin")
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"] == MSG_ONLY_SUPER_CREATE
    assert auth.count_users() == before
    assert "newadmin" not in {u["username"] for u in auth.list_users()}

    # Creating a regular member still works for a regular admin.
    resp = _create_account(client, h.admin2_headers, "newuser", role="user", display_name="New User")
    assert resp.status_code == 200, resp.text
    created = resp.json()["user"]
    assert created["role"] == "user" and created["is_super"] is False and created["display_name"] == "New User"
    assert auth.count_users() == before + 1

    # Promoting an ordinary member to admin is super-only, and a mixed payload must not partially apply.
    resp = client.patch(f"/api/admin/users/{h.member['id']}", headers=h.admin2_headers, json={"role": "admin"})
    assert resp.status_code == 403 and resp.json()["detail"] == MSG_ONLY_SUPER_CREATE
    resp = client.patch(
        f"/api/admin/users/{h.member['id']}",
        headers=h.admin2_headers,
        json={"role": "admin", "display_name": "Escalated"},
    )
    assert resp.status_code == 403 and resp.json()["detail"] == MSG_ONLY_SUPER_CREATE
    member = auth.get_user(h.member["id"])
    assert member["role"] == "user" and member["is_super"] is False and member["display_name"] == "Member"

    resp = client.patch(f"/api/admin/users/{created['id']}", headers=h.admin2_headers, json={"role": "admin"})
    assert resp.status_code == 403 and resp.json()["detail"] == MSG_ONLY_SUPER_CREATE
    assert auth.get_user(created["id"])["role"] == "user"

    # The regular admin's own flags are unchanged.
    me = client.get("/api/auth/me", headers=h.admin2_headers).json()
    assert me["user"]["role"] == "admin" and me["user"]["is_super"] is False
    assert _count("SELECT COUNT(*) FROM users WHERE super_admin=1") == 1


def test_regular_admin_overreach_stays_403_with_cap_duplicate_and_invalid_values(api_env):
    """Permission-first: a regular admin trying to create/edit an admin is always 403, even if the request
    would also hit the user cap, a duplicate username, or an invalid role/status/password value."""

    client = api_env.client
    h = _setup_roles(client)
    ah = h.admin2_headers
    resp = _create_account(client, h.root_headers, "admin3", role="admin", display_name="Admin Three")
    assert resp.status_code == 200, resp.text
    third = resp.json()["user"]
    assert third["role"] == "admin" and third["is_super"] is False
    assert auth.count_users() == 4

    # --- create admin while the account cap is reached ---
    assert client.patch("/api/admin/settings", headers=h.root_headers, json={"max_users": 4}).status_code == 200
    resp = _create_account(client, ah, "newadmin", role="admin")
    assert resp.status_code == 403, (resp.status_code, resp.text)
    assert resp.json()["detail"] == MSG_ONLY_SUPER_CREATE
    # Creating an ordinary member at the cap still reports the quota (valid user management unchanged).
    resp = _create_account(client, ah, "newmember", role="user")
    assert resp.status_code == 409 and resp.json()["detail"] == _max_users_msg(4), resp.text
    # Duplicate / invalid credential / invalid username admin-create attempts are all 403 at the HTTP layer.
    for payload in (
        {"username": "root", "password": PWD, "role": "admin"},
        {"username": "newadmin", "password": "short", "role": "admin"},
        {"username": "x", "password": PWD, "role": "admin"},
        {"username": "newadmin", "password": PWD, "role": "admin", "display_name": "x"},
    ):
        resp = client.post("/api/admin/users", headers=ah, json=payload)
        assert resp.status_code == 403, (payload, resp.status_code, resp.text)
        assert resp.json()["detail"] == MSG_ONLY_SUPER_CREATE, (payload, resp.text)
    assert auth.count_users() == 4 and "newadmin" not in {u["username"] for u in auth.list_users()}

    # Direct service-layer guard also precedes cap/duplicate checks whenever the acting admin is passed in.
    for username in ("root", "newadmin"):
        with pytest.raises(auth.AuthForbiddenError) as excinfo:
            auth.register_user(username, PWD, role="admin", created_by=h.root["id"], actor=h.admin2)
        assert str(excinfo.value) == MSG_ONLY_SUPER_CREATE, username

    # --- edit another admin with invalid role/status/password values ---
    assert client.patch("/api/admin/settings", headers=h.root_headers, json={"max_users": 20}).status_code == 200
    for payload in (
        {"role": "owner"},
        {"status": "locked"},
        {"password": "short"},
        {"display_name": "Hijacked", "role": "owner"},
    ):
        resp = client.patch(f"/api/admin/users/{third['id']}", headers=ah, json=payload)
        assert resp.status_code == 403, (payload, resp.status_code, resp.text)
        assert resp.json()["detail"] == MSG_ONLY_SUPER_MANAGE, (payload, resp.text)
    # --- edit the super admin with invalid values: protection message wins for role/status changes ---
    for payload, expected_detail in (
        ({"role": "owner"}, MSG_SUPER_DEMOTE_DISABLE),
        ({"status": "locked"}, MSG_SUPER_DEMOTE_DISABLE),
        ({"password": "short"}, MSG_ONLY_SUPER_MANAGE),
        ({"role": "admin"}, MSG_ONLY_SUPER_MANAGE),  # even a no-op role "change" is still managing an admin
        ({"display_name": "Hijacked"}, MSG_ONLY_SUPER_MANAGE),
    ):
        resp = client.patch(f"/api/admin/users/{h.root['id']}", headers=ah, json=payload)
        assert resp.status_code == 403, (payload, resp.status_code, resp.text)
        assert resp.json()["detail"] == expected_detail, (payload, resp.text)

    # Direct auth-layer checks use the same permission-first ordering.
    with pytest.raises(auth.AuthForbiddenError) as excinfo:
        auth.update_user(h.admin2, third["id"], role="owner")
    assert str(excinfo.value) == MSG_ONLY_SUPER_MANAGE
    with pytest.raises(auth.AuthForbiddenError) as excinfo:
        auth.update_user(h.admin2, h.root["id"], status="locked")
    assert str(excinfo.value) == MSG_SUPER_DEMOTE_DISABLE

    # Targets and attacker state are unchanged; admin3 can still log in.
    third_after = auth.get_user(third["id"])
    assert third_after["role"] == "admin" and third_after["status"] == "active" and third_after["display_name"] == "Admin Three"
    root_after = auth.get_user(h.root["id"])
    assert root_after["role"] == "admin" and root_after["status"] == "active" and root_after["is_super"] is True
    assert client.get("/api/auth/me", headers=ah).status_code == 200
    _, third_token = _login_api(client, "admin3", PWD)
    assert client.get("/api/auth/me", headers=_bearer(third_token)).status_code == 200

    # Ordinary member targets are still validated / updated normally by a regular admin.
    assert client.patch(f"/api/admin/users/{h.member['id']}", headers=ah, json={"role": "owner"}).status_code == 400
    resp = client.patch(f"/api/admin/users/{h.member['id']}", headers=ah, json={"role": "admin"})
    assert resp.status_code == 403 and resp.json()["detail"] == MSG_ONLY_SUPER_CREATE
    resp = client.patch(f"/api/admin/users/{h.member['id']}", headers=ah, json={"display_name": "Member Renamed"})
    assert resp.status_code == 200 and resp.json()["user"]["display_name"] == "Member Renamed"


def test_regular_admin_cannot_manage_admin_accounts_or_admin_sessions(api_env):
    client = api_env.client
    h = _setup_roles(client)

    # A second regular admin "admin3" created by the super admin.
    resp = _create_account(client, h.root_headers, "admin3", role="admin", display_name="Admin Three")
    assert resp.status_code == 200, resp.text
    third = resp.json()["user"]
    assert third["role"] == "admin" and third["is_super"] is False
    _, third_token = _login_api(client, "admin3", PWD)
    third_headers = _bearer(third_token)
    third_sid = _sid(third_token)
    root_sid = _sid(h.root_token)

    # Reading admin surfaces is allowed for every admin (including the settings with can_edit=false).
    for path in ("/api/admin/users", "/api/admin/sessions", "/api/admin/events", "/api/admin/settings", "/api/admin/overview"):
        resp = client.get(path, headers=h.admin2_headers)
        assert resp.status_code == 200, (path, resp.status_code, resp.text[:200])
    assert client.get("/api/admin/settings", headers=h.admin2_headers).json()["can_edit"] is False

    # A regular admin cannot edit, disable, demote, reset, delete or revoke sessions of another regular admin.
    manage_attempts = [
        ("PATCH", f"/api/admin/users/{third['id']}", {"display_name": "Hijacked"}),
        ("PATCH", f"/api/admin/users/{third['id']}", {"role": "user"}),
        ("PATCH", f"/api/admin/users/{third['id']}", {"status": "disabled"}),
        ("PATCH", f"/api/admin/users/{third['id']}", {"password": PWD2}),
        ("DELETE", f"/api/admin/users/{third['id']}", None),
        ("POST", f"/api/admin/users/{third['id']}/revoke-sessions", None),
        ("DELETE", f"/api/admin/sessions/{third_sid}", None),
    ]
    for method, path, payload in manage_attempts:
        resp = _request(client, method, path, h.admin2_headers, payload)
        assert resp.status_code == 403, (method, path, resp.status_code, resp.text)
        assert resp.json()["detail"] == MSG_ONLY_SUPER_MANAGE, (method, path, resp.text)

    # ...nor manage the super admin in any way. Every denial mentions the super admin.
    super_attempts = [
        ("PATCH", f"/api/admin/users/{h.root['id']}", {"display_name": "Hijacked"}, MSG_ONLY_SUPER_MANAGE),
        ("PATCH", f"/api/admin/users/{h.root['id']}", {"role": "user"}, MSG_SUPER_DEMOTE_DISABLE),
        ("PATCH", f"/api/admin/users/{h.root['id']}", {"status": "disabled"}, MSG_SUPER_DEMOTE_DISABLE),
        ("PATCH", f"/api/admin/users/{h.root['id']}", {"password": PWD2}, MSG_ONLY_SUPER_MANAGE),
        ("DELETE", f"/api/admin/users/{h.root['id']}", None, MSG_SUPER_DELETE),
        ("POST", f"/api/admin/users/{h.root['id']}/revoke-sessions", None, MSG_ONLY_SUPER_MANAGE),
        ("DELETE", f"/api/admin/sessions/{root_sid}", None, MSG_ONLY_SUPER_MANAGE),
    ]
    for method, path, payload, expected_detail in super_attempts:
        resp = _request(client, method, path, h.admin2_headers, payload)
        assert resp.status_code == 403, (method, path, resp.status_code, resp.text)
        assert resp.json()["detail"] == expected_detail, (method, path, resp.text)

    # Targets are untouched and their sessions stay valid; only the audited state changed.
    third_after = auth.get_user(third["id"])
    assert third_after["role"] == "admin" and third_after["status"] == "active" and third_after["display_name"] == "Admin Three"
    assert third_after["is_super"] is False
    assert client.get("/api/auth/me", headers=third_headers).status_code == 200
    assert client.get("/api/auth/me", headers=h.root_headers).status_code == 200
    assert auth.authenticate("admin3", PWD)["id"] == third["id"]
    assert auth.authenticate("root", PWD)["is_super"] is True
    assert _count("SELECT COUNT(*) FROM users WHERE super_admin=1") == 1


def test_regular_admin_self_protection_and_user_management_still_work(api_env):
    client = api_env.client
    h = _setup_roles(client)
    admin2, ah = h.admin2, h.admin2_headers

    # Can edit own display name.
    resp = client.patch(f"/api/admin/users/{admin2['id']}", headers=ah, json={"display_name": "Admin Two Renamed"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["user"]["display_name"] == "Admin Two Renamed" and resp.json()["user"]["is_super"] is False

    # Self-protection: cannot change own role/status, reset own password through PATCH, or delete self.
    for payload in ({"role": "user"}, {"status": "disabled"}, {"password": PWD2}):
        resp = client.patch(f"/api/admin/users/{admin2['id']}", headers=ah, json=payload)
        assert resp.status_code == 403, (payload, resp.status_code, resp.text)
    assert client.delete(f"/api/admin/users/{admin2['id']}", headers=ah).status_code == 403
    me = client.get("/api/auth/me", headers=ah).json()["user"]
    assert me["role"] == "admin" and me["status"] == "active" and me["is_super"] is False

    # Self-service password change works, keeps the current session and invalidates the old password.
    resp = client.post("/api/auth/change-password", headers=ah, json={"current_password": PWD, "new_password": PWD2})
    assert resp.status_code == 200, resp.text
    assert client.get("/api/auth/me", headers=ah).status_code == 200
    assert client.post("/api/auth/login", json={"username": "admin2", "password": PWD}).status_code == 401
    _, admin2_token2 = _login_api(client, "admin2", PWD2)
    ah2 = _bearer(admin2_token2)

    # A regular admin can still fully manage role=user accounts.
    resp = _create_account(client, ah2, "managed", role="user", display_name="Managed")
    assert resp.status_code == 200, resp.text
    managed = resp.json()["user"]
    assert managed["role"] == "user" and managed["is_super"] is False

    resp = client.patch(f"/api/admin/users/{managed['id']}", headers=ah2, json={"display_name": "Managed Renamed"})
    assert resp.status_code == 200 and resp.json()["user"]["display_name"] == "Managed Renamed"

    resp = client.patch(f"/api/admin/users/{managed['id']}", headers=ah2, json={"password": PWD3})
    assert resp.status_code == 200, resp.text
    assert client.post("/api/auth/login", json={"username": "managed", "password": PWD}).status_code == 401
    _, managed_token = _login_api(client, "managed", PWD3)

    resp = client.patch(f"/api/admin/users/{managed['id']}", headers=ah2, json={"status": "disabled"})
    assert resp.status_code == 200 and resp.json()["user"]["status"] == "disabled"
    assert client.get("/api/auth/me", headers=_bearer(managed_token)).status_code == 401
    assert client.post("/api/auth/login", json={"username": "managed", "password": PWD3}).status_code == 403
    resp = client.patch(f"/api/admin/users/{managed['id']}", headers=ah2, json={"status": "active"})
    assert resp.status_code == 200 and resp.json()["user"]["status"] == "active"
    _, managed_token2 = _login_api(client, "managed", PWD3)

    resp = client.post(f"/api/admin/users/{managed['id']}/revoke-sessions", headers=ah2)
    assert resp.status_code == 200 and resp.json()["ok"] is True
    assert client.get("/api/auth/me", headers=_bearer(managed_token2)).status_code == 401

    resp = client.delete(f"/api/admin/users/{managed['id']}", headers=ah2)
    assert resp.status_code == 200 and resp.json()["deleted"] == managed["id"]
    assert auth.get_user(managed["id"]) is None

    # A still has admin read access; root is untouched.
    assert client.get("/api/admin/users", headers=ah2).status_code == 200
    assert client.get("/api/auth/me", headers=h.root_headers).json()["user"]["is_super"] is True


def test_super_admin_can_manage_other_admins(api_env):
    client = api_env.client
    h = _setup_roles(client)
    sh = h.root_headers

    resp = _create_account(client, sh, "admin3", role="admin", display_name="Admin Three")
    assert resp.status_code == 200, resp.text
    third = resp.json()["user"]
    assert third["role"] == "admin" and third["is_super"] is False
    resp = _create_account(client, sh, "admin4", role="admin", display_name="Admin Four")
    assert resp.status_code == 200, resp.text
    fourth = resp.json()["user"]
    assert fourth["role"] == "admin" and fourth["is_super"] is False
    _, third_token = _login_api(client, "admin3", PWD)
    third_headers = _bearer(third_token)

    # Super can edit another admin's profile and demote/promote it.
    resp = client.patch(f"/api/admin/users/{third['id']}", headers=sh, json={"display_name": "Admin Three Edited"})
    assert resp.status_code == 200 and resp.json()["user"]["display_name"] == "Admin Three Edited"
    assert resp.json()["user"]["is_super"] is False
    resp = client.patch(f"/api/admin/users/{third['id']}", headers=sh, json={"role": "user"})
    assert resp.status_code == 200 and resp.json()["user"]["role"] == "user" and resp.json()["user"]["is_super"] is False
    resp = client.patch(f"/api/admin/users/{third['id']}", headers=sh, json={"role": "admin"})
    assert resp.status_code == 200 and resp.json()["user"]["role"] == "admin" and resp.json()["user"]["is_super"] is False

    # Super can disable another admin (its sessions die), then re-enable it.
    resp = client.patch(f"/api/admin/users/{third['id']}", headers=sh, json={"status": "disabled"})
    assert resp.status_code == 200 and resp.json()["user"]["status"] == "disabled"
    assert client.get("/api/auth/me", headers=third_headers).status_code == 401
    assert client.post("/api/auth/login", json={"username": "admin3", "password": PWD}).status_code == 403
    resp = client.patch(f"/api/admin/users/{third['id']}", headers=sh, json={"status": "active"})
    assert resp.status_code == 200 and resp.json()["user"]["status"] == "active"
    _, third_token2 = _login_api(client, "admin3", PWD)
    third_headers2 = _bearer(third_token2)

    # Super can reset another admin's password: all its sessions are revoked, old password dies, new one works.
    resp = client.patch(f"/api/admin/users/{third['id']}", headers=sh, json={"password": PWD2})
    assert resp.status_code == 200, resp.text
    assert resp.json()["user"]["id"] == third["id"] and resp.json()["user"]["role"] == "admin" and resp.json()["user"]["is_super"] is False
    assert client.get("/api/auth/me", headers=third_headers2).status_code == 401
    assert client.post("/api/auth/login", json={"username": "admin3", "password": PWD}).status_code == 401
    _, third_token3 = _login_api(client, "admin3", PWD2)
    assert client.get("/api/auth/me", headers=_bearer(third_token3)).status_code == 200

    # Super can revoke one specific session of another admin by id...
    third_sid3 = _sid(third_token3)
    resp = client.delete(f"/api/admin/sessions/{third_sid3}", headers=sh)
    assert resp.status_code == 200 and resp.json()["ok"] is True
    assert all(s["id"] != third_sid3 for s in resp.json()["sessions"])
    assert client.get("/api/auth/me", headers=_bearer(third_token3)).status_code == 401
    _, third_token4 = _login_api(client, "admin3", PWD2)

    # ...and revoke all remaining sessions of that admin, then delete the admin.
    resp = client.post(f"/api/admin/users/{third['id']}/revoke-sessions", headers=sh)
    assert resp.status_code == 200 and resp.json()["ok"] is True and resp.json()["revoked"] >= 1
    assert client.get("/api/auth/me", headers=_bearer(third_token4)).status_code == 401
    resp = client.delete(f"/api/admin/users/{third['id']}", headers=sh)
    assert resp.status_code == 200 and resp.json()["deleted"] == third["id"]
    assert auth.get_user(third["id"]) is None
    assert client.post("/api/auth/login", json={"username": "admin3", "password": PWD2}).status_code == 401

    # Super can promote an ordinary member to admin and demote it back; is_super stays False throughout.
    resp = client.patch(f"/api/admin/users/{h.member['id']}", headers=sh, json={"role": "admin"})
    assert resp.status_code == 200 and resp.json()["user"]["role"] == "admin" and resp.json()["user"]["is_super"] is False
    resp = client.patch(f"/api/admin/users/{h.member['id']}", headers=sh, json={"role": "user"})
    assert resp.status_code == 200 and resp.json()["user"]["role"] == "user" and resp.json()["user"]["is_super"] is False

    # Super can also delete the other (never logged in) admin.
    resp = client.delete(f"/api/admin/users/{fourth['id']}", headers=sh)
    assert resp.status_code == 200 and resp.json()["deleted"] == fourth["id"]
    assert auth.get_user(fourth["id"]) is None

    assert auth.count_users() == 3  # root + admin2 + member (admin3/admin4 were deleted)
    assert {u["username"] for u in auth.list_users()} == {"root", "admin2", "member"}
    assert _count("SELECT COUNT(*) FROM users WHERE super_admin=1") == 1
    me = client.get("/api/auth/me", headers=sh).json()
    assert me["user"]["is_super"] is True and me["user"]["role"] == "admin"
    assert client.get("/api/auth/me", headers=h.member_headers).status_code == 200


def test_transfer_super_admin_helper_moves_protection_to_another_active_admin(v37_env):
    """Optional local recovery helper (scripts/set_super_admin.py): exactly one super flag is kept."""

    root, _ = auth.register_user("root", PWD)
    admin2, _ = auth.register_user("admin2", PWD, role="admin", created_by=root["id"], actor=root)
    member, _ = auth.register_user("member", PWD)
    disabled_admin, _ = auth.register_user("disabled_admin", PWD, role="admin", created_by=root["id"], actor=root)
    disabled_admin = auth.update_user(root, disabled_admin["id"], status="disabled")
    assert disabled_admin["role"] == "admin" and disabled_admin["status"] == "disabled"

    # Only an active administrator can receive the protected flag.
    for invalid_target in ("member", "disabled_admin"):
        with pytest.raises(auth.AuthForbiddenError):
            auth.transfer_super_admin(invalid_target)
    with pytest.raises(auth.AuthNotFoundError):
        auth.transfer_super_admin("nobody")
    assert auth.get_user(root["id"])["is_super"] is True  # failed transfers changed nothing

    moved = auth.transfer_super_admin("admin2")
    assert moved["id"] == admin2["id"] and moved["role"] == "admin" and moved["is_super"] is True
    assert auth.get_user(root["id"])["is_super"] is False
    assert auth.get_user(admin2["id"])["is_super"] is True
    assert _count("SELECT COUNT(*) FROM users WHERE super_admin=1") == 1

    # The new super admin is protected; the old super admin is now an ordinary admin and can be managed by the new one.
    with pytest.raises(auth.AuthForbiddenError) as excinfo:
        auth.update_user(moved, moved["id"], role="user")
    assert str(excinfo.value) == MSG_SUPER_DEMOTE_DISABLE
    with pytest.raises(auth.AuthForbiddenError) as excinfo:
        auth.delete_user(moved, moved["id"])
    assert str(excinfo.value) == MSG_SUPER_DELETE
    old_super_now_user = auth.update_user(moved, root["id"], role="user")
    assert old_super_now_user["role"] == "user" and old_super_now_user["is_super"] is False
    assert auth.authenticate("root", PWD)["is_super"] is False
    assert _count("SELECT COUNT(*) FROM users WHERE super_admin=1") == 1


# ===========================================================================
# 3. System settings: defaults, GET/PATCH shape, validation, super-only edits
# ===========================================================================
def test_settings_defaults_shape_and_super_only_edit(api_env):
    client = api_env.client
    h = _setup_roles(client)

    expected_default = {
        "allow_registration": True,
        "max_users": DEFAULT_MAX_USERS,
        "max_sessions_per_user": DEFAULT_MAX_SESSIONS,
        "user_count": 3,
    }
    for headers, can_edit in ((h.root_headers, True), (h.admin2_headers, False)):
        resp = client.get("/api/admin/settings", headers=headers)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert set(body) == {"allow_registration", "max_users", "max_sessions_per_user", "user_count", "can_edit"}
        assert body == {**expected_default, "can_edit": can_edit}, body
    assert client.get("/api/admin/settings", headers=h.member_headers).status_code == 403
    assert client.get("/api/admin/settings").status_code == 401

    # A regular admin cannot PATCH any setting (single or mixed payloads); nothing changes and no event is written.
    blocked_payloads = (
        {"allow_registration": False},
        {"max_users": 30},
        {"max_sessions_per_user": 2},
        {"allow_registration": True, "max_sessions_per_user": 1},
    )
    for payload in blocked_payloads:
        resp = client.patch("/api/admin/settings", headers=h.admin2_headers, json=payload)
        assert resp.status_code == 403, (payload, resp.status_code, resp.text)
        assert resp.json()["detail"] == MSG_ONLY_SUPER_SETTINGS, (payload, resp.text)
    assert client.get("/api/admin/settings", headers=h.root_headers).json() == {**expected_default, "can_edit": True}

    # The super admin can PATCH any subset; each success returns exactly the GET structure with can_edit=true.
    cases = [
        ({"max_users": 5}, {"allow_registration": True, "max_users": 5, "max_sessions_per_user": 3, "user_count": 3, "can_edit": True}),
        ({"max_sessions_per_user": 2}, {"allow_registration": True, "max_users": 5, "max_sessions_per_user": 2, "user_count": 3, "can_edit": True}),
        ({"allow_registration": False}, {"allow_registration": False, "max_users": 5, "max_sessions_per_user": 2, "user_count": 3, "can_edit": True}),
        (
            {"allow_registration": True, "max_users": 8, "max_sessions_per_user": 4},
            {"allow_registration": True, "max_users": 8, "max_sessions_per_user": 4, "user_count": 3, "can_edit": True},
        ),
    ]
    for payload, expected in cases:
        resp = client.patch("/api/admin/settings", headers=h.root_headers, json=payload)
        assert resp.status_code == 200, (payload, resp.status_code, resp.text)
        assert resp.json() == expected, (payload, resp.text)
        assert client.get("/api/admin/settings", headers=h.root_headers).json() == expected
        assert client.get("/api/admin/settings", headers=h.admin2_headers).json() == {**expected, "can_edit": False}

    # PATCHing settings never changes account rows.
    assert auth.count_users() == 3
    assert auth.allow_registration() is True


def test_settings_patch_validation_ranges_and_events(api_env):
    client = api_env.client
    h = _setup_roles(client)
    current = client.get("/api/admin/settings", headers=h.root_headers).json()
    assert current["user_count"] == 3 and current["max_users"] == 20 and current["max_sessions_per_user"] == 3
    settings_events_before = [e for e in auth.list_admin_events(200) if e["action"] == "settings.update"]

    invalid_payloads = [
        {},  # at least one field is required
        {"max_users": 0},
        {"max_users": 501},
        {"max_users": -5},
        {"max_users": 2},  # below the current account count (3)
        {"max_sessions_per_user": 0},
        {"max_sessions_per_user": 11},
        {"max_sessions_per_user": -1},
        {"max_users": "abc"},
        {"max_users": "3"},
        {"max_users": 2.5},
        {"max_users": 2.0},
        {"max_users": True},
        {"max_sessions_per_user": "many"},
        {"allow_registration": "maybe"},
        {"allow_registration": 1},
        {"allow_registration": False, "max_users": 2},  # invalid second field: must not persist allow_registration=False
        {"max_users": 10, "max_sessions_per_user": 11},  # one invalid field must reject the whole PATCH
    ]
    for payload in invalid_payloads:
        resp = client.patch("/api/admin/settings", headers=h.root_headers, json=payload)
        assert resp.status_code == 400, (payload, resp.status_code, resp.text)
        detail = resp.json().get("detail")
        assert isinstance(detail, str) and re.search(r"[\u4e00-\u9fff]", detail), (payload, resp.text)

    # No invalid PATCH was partially applied or audited.
    assert client.get("/api/admin/settings", headers=h.root_headers).json() == current
    assert [e for e in auth.list_admin_events(200) if e["action"] == "settings.update"] == settings_events_before

    # Boundary values accepted: max_users == current count, max_users == 500, max_sessions 10 and 1.
    assert client.patch("/api/admin/settings", headers=h.root_headers, json={"max_users": 3}).status_code == 200
    assert client.patch("/api/admin/settings", headers=h.root_headers, json={"max_users": 500}).status_code == 200
    assert client.patch("/api/admin/settings", headers=h.root_headers, json={"max_sessions_per_user": 10}).status_code == 200
    assert client.patch("/api/admin/settings", headers=h.root_headers, json={"max_sessions_per_user": 1}).status_code == 200

    # Still impossible to lower max_users below the current count (3).
    resp = client.patch("/api/admin/settings", headers=h.root_headers, json={"max_users": 2})
    assert resp.status_code == 400
    assert client.get("/api/admin/settings", headers=h.root_headers).json()["max_users"] == 500

    # settings.update events record the changed fields (newest first), with no extra keys for untouched settings.
    events = [e for e in auth.list_admin_events(50) if e["action"] == "settings.update"]
    assert len(events) == 4, [e["detail"] for e in events]
    assert events[0]["detail"] == {"max_sessions_per_user": 1}
    assert events[1]["detail"] == {"max_sessions_per_user": 10}
    assert events[2]["detail"] == {"max_users": 500}
    assert events[3]["detail"] == {"max_users": 3}
    assert all(e["actor_username"] == "root" for e in events)
    # Mixed valid subset (allow_registration + max_sessions) is audited together in one event.
    resp = client.patch(
        "/api/admin/settings",
        headers=h.root_headers,
        json={"allow_registration": False, "max_sessions_per_user": 2, "max_users": 20},
    )
    assert resp.status_code == 200, resp.text
    newest = [e for e in auth.list_admin_events(5) if e["action"] == "settings.update"][0]
    assert newest["detail"] == {"allow_registration": False, "max_sessions_per_user": 2, "max_users": 20}, newest["detail"]
    assert client.get("/api/admin/settings", headers=h.root_headers).json() == {
        "allow_registration": False,
        "max_users": 20,
        "max_sessions_per_user": 2,
        "user_count": 3,
        "can_edit": True,
    }


# ===========================================================================
# 4. max_users and max_sessions_per_user enforcement
# ===========================================================================
def test_max_users_limit_self_register_admin_create_and_registration_full(api_env):
    client = api_env.client
    root_resp = client.post("/api/auth/register", json={"username": "root", "password": PWD})
    assert root_resp.status_code == 200, root_resp.text
    root_data = root_resp.json()
    root, root_token = root_data["user"], root_data["token"]
    assert root_data["setup"] is True and root["is_super"] is True
    rh = _bearer(root_token)

    resp = client.patch("/api/admin/settings", headers=rh, json={"max_users": 2})
    assert resp.status_code == 200 and resp.json()["user_count"] == 1 and resp.json()["max_users"] == 2
    status = client.get("/api/auth/status").json()
    assert status["max_users"] == 2 and status["user_count"] == 1 and status["registration_full"] is False

    # Account #2 via self-registration is allowed; the cap is now reached.
    resp = client.post("/api/auth/register", json={"username": "second", "password": PWD, "display_name": "Second"})
    assert resp.status_code == 200, resp.text
    second_data = resp.json()
    second, second_token = second_data["user"], second_data["token"]
    assert second_data["setup"] is False and second["role"] == "user" and second["is_super"] is False
    status = client.get("/api/auth/status").json()
    assert status["user_count"] == 2 and status["max_users"] == 2 and status["registration_full"] is True

    # Account #3 via self-registration -> 409 with the exact message; no account and no session are created.
    sessions_before = _count("SELECT COUNT(*) FROM user_sessions")
    resp = client.post("/api/auth/register", json={"username": "third", "password": PWD})
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"] == _max_users_msg(2)
    assert auth.count_users() == 2 and "third" not in {u["username"] for u in auth.list_users()}
    assert _count("SELECT COUNT(*) FROM user_sessions") == sessions_before

    # Admin creation is capped as well, both for the super admin and for a regular admin.
    resp = _create_account(client, rh, "third", role="user")
    assert resp.status_code == 409 and resp.json()["detail"] == _max_users_msg(2)
    resp = client.patch(f"/api/admin/users/{second['id']}", headers=rh, json={"role": "admin"})
    assert resp.status_code == 200 and resp.json()["user"]["role"] == "admin" and resp.json()["user"]["is_super"] is False
    resp = _create_account(client, _bearer(second_token), "third", role="user")
    assert resp.status_code == 409 and resp.json()["detail"] == _max_users_msg(2)
    assert auth.count_users() == 2

    # Lowering max_users below the current account count is rejected and leaves the cap unchanged.
    resp = client.patch("/api/admin/settings", headers=rh, json={"max_users": 1})
    assert resp.status_code == 400
    assert client.get("/api/admin/settings", headers=rh).json()["max_users"] == 2
    assert client.get("/api/auth/status").json()["registration_full"] is True

    # Raising the cap reopens both self-registration (#3) and admin creation (#4) until the new cap is hit.
    resp = client.patch("/api/admin/settings", headers=rh, json={"max_users": 4})
    assert resp.status_code == 200
    status = client.get("/api/auth/status").json()
    assert status["user_count"] == 2 and status["max_users"] == 4 and status["registration_full"] is False
    resp = client.post("/api/auth/register", json={"username": "third", "password": PWD})
    assert resp.status_code == 200 and resp.json()["user"]["role"] == "user"
    resp = _create_account(client, _bearer(second_token), "fourth", role="user")
    assert resp.status_code == 200 and resp.json()["user"]["role"] == "user"
    assert auth.count_users() == 4
    status = client.get("/api/auth/status").json()
    assert status["user_count"] == 4 and status["registration_full"] is True

    # At the new cap both paths fail with N=4.
    resp = client.post("/api/auth/register", json={"username": "fifth", "password": PWD})
    assert resp.status_code == 409 and resp.json()["detail"] == _max_users_msg(4)
    resp = _create_account(client, rh, "fifth", role="user")
    assert resp.status_code == 409 and resp.json()["detail"] == _max_users_msg(4)
    assert auth.count_users() == 4

    # Setting max_users equal to the current count is allowed; lowering it one below is not.
    assert client.patch("/api/admin/settings", headers=rh, json={"max_users": 4}).status_code == 200
    assert client.patch("/api/admin/settings", headers=rh, json={"max_users": 3}).status_code == 400
    # Existing accounts can still log in at the cap.
    assert client.post("/api/auth/login", json={"username": "third", "password": PWD}).status_code == 200


def test_bootstrap_bypasses_max_users_limit(api_env):
    client = api_env.client
    # Simulate a persisted cap of 1 before any account exists (e.g. restored DB/settings).
    auth.set_system_setting("max_users", "1")
    status = client.get("/api/auth/status").json()
    assert status["needs_setup"] is True and status["max_users"] == 1 and status["user_count"] == 0
    assert status["registration_full"] is False

    # The very first initialization account must always be allowed, even at max_users=1.
    resp = client.post("/api/auth/register", json={"username": "root", "password": PWD})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["setup"] is True and data["user"]["role"] == "admin" and data["user"]["is_super"] is True
    assert auth.count_users() == 1
    status = client.get("/api/auth/status").json()
    assert status["user_count"] == 1 and status["max_users"] == 1 and status["registration_full"] is True

    # Everything after bootstrap is capped with N=1.
    resp = client.post("/api/auth/register", json={"username": "second", "password": PWD})
    assert resp.status_code == 409 and resp.json()["detail"] == _max_users_msg(1)
    resp = _create_account(client, _bearer(data["token"]), "second", role="user")
    assert resp.status_code == 409 and resp.json()["detail"] == _max_users_msg(1)
    assert auth.count_users() == 1

    # The bootstrap admin can still log in at the cap (a second session is allowed by default max_sessions=3).
    assert client.post("/api/auth/login", json={"username": "root", "password": PWD}).status_code == 200


def test_max_sessions_limit_counts_register_auto_session_and_login(api_env):
    client = api_env.client
    root_resp = client.post("/api/auth/register", json={"username": "root", "password": PWD})
    assert root_resp.status_code == 200, root_resp.text
    root_data = root_resp.json()
    root, s1 = root_data["user"], root_data["token"]
    rh = _bearer(s1)
    assert client.patch("/api/admin/settings", headers=rh, json={"max_sessions_per_user": 2}).status_code == 200

    # Registration auto-login already consumed one slot.
    s1_sid = _sid(s1)
    me = client.get("/api/auth/me", headers=rh).json()
    assert me["limits"] == {"max_users": DEFAULT_MAX_USERS, "max_sessions_per_user": 2}
    assert me["active_sessions"] == 1
    sess = client.get("/api/auth/sessions", headers=rh).json()
    assert set(sess) == {"sessions", "limit"} and sess["limit"] == 2 and len(sess["sessions"]) == 1

    # Second login is allowed and reaches the limit.
    _, s2 = _login_api(client, "root", PWD)
    s2_sid = _sid(s2)
    me2 = client.get("/api/auth/me", headers=_bearer(s2)).json()
    assert me2["active_sessions"] == 2 and me2["session"]["current"] is True and me2["session"]["id"] == s2_sid
    sess = client.get("/api/auth/sessions", headers=_bearer(s2)).json()
    assert sess["limit"] == 2 and len(sess["sessions"]) == 2
    assert [x["id"] for x in sess["sessions"] if x["current"]] == [s2_sid]

    # Third login -> 409 with the exact message; old sessions stay valid and no new session is created.
    resp = client.post("/api/auth/login", json={"username": "root", "password": PWD})
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"] == _max_sessions_msg(2)
    assert client.get("/api/auth/me", headers=_bearer(s1)).status_code == 200
    assert client.get("/api/auth/me", headers=_bearer(s2)).status_code == 200
    assert _count("SELECT COUNT(*) FROM user_sessions WHERE user_id=?", (root["id"],)) == 2

    # Register auto-session counts for a brand-new account too: register (1) + login (2) ok, next login 409.
    resp = client.post("/api/auth/register", json={"username": "second", "password": PWD})
    assert resp.status_code == 200, resp.text
    second, u1 = resp.json()["user"], resp.json()["token"]
    assert client.get("/api/auth/me", headers=_bearer(u1)).json()["active_sessions"] == 1
    _, u2 = _login_api(client, "second", PWD)
    assert client.get("/api/auth/me", headers=_bearer(u2)).json()["active_sessions"] == 2
    resp = client.post("/api/auth/login", json={"username": "second", "password": PWD})
    assert resp.status_code == 409 and resp.json()["detail"] == _max_sessions_msg(2)
    assert client.get("/api/auth/me", headers=_bearer(u1)).status_code == 200
    assert client.get("/api/auth/me", headers=_bearer(u2)).status_code == 200

    # Revoking one of root's sessions frees exactly one slot; the other session stays valid.
    resp = client.delete(f"/api/auth/sessions/{s1_sid}", headers=_bearer(s2))
    assert resp.status_code == 200, resp.text
    assert [x["id"] for x in resp.json()["sessions"]] == [s2_sid]
    assert client.get("/api/auth/me", headers=_bearer(s1)).status_code == 401
    _, s3 = _login_api(client, "root", PWD)
    assert client.get("/api/auth/me", headers=_bearer(s3)).json()["active_sessions"] == 2
    assert client.get("/api/auth/me", headers=_bearer(s2)).status_code == 200

    # An expired session no longer counts: expire s2 and a fresh login is accepted again.
    with db.write_conn() as conn:
        conn.execute("UPDATE user_sessions SET expires_at=? WHERE id=?", ("2000-01-01T00:00:00+08:00", s2_sid))
    assert client.get("/api/auth/me", headers=_bearer(s2)).status_code == 401
    _, s4 = _login_api(client, "root", PWD)
    me4 = client.get("/api/auth/me", headers=_bearer(s4)).json()
    assert me4["active_sessions"] == 2  # s3 + s4; expired s2 is not counted
    assert len(client.get("/api/auth/sessions", headers=_bearer(s4)).json()["sessions"]) == 2


def test_session_limit_for_admin_created_accounts_and_lowering_limit(api_env):
    client = api_env.client
    root_resp = client.post("/api/auth/register", json={"username": "root", "password": PWD})
    assert root_resp.status_code == 200, root_resp.text
    root_data = root_resp.json()
    root, root_token = root_data["user"], root_data["token"]
    rh = _bearer(root_token)
    assert client.patch("/api/admin/settings", headers=rh, json={"max_sessions_per_user": 2}).status_code == 200

    # Admin-created accounts do not get an automatic session.
    resp = _create_account(client, rh, "created", role="user")
    assert resp.status_code == 200, resp.text
    created = resp.json()["user"]
    assert _count("SELECT COUNT(*) FROM user_sessions WHERE user_id=?", (created["id"],)) == 0

    # First and second login fill the two slots; the third login is rejected with N=2.
    _, v1 = _login_api(client, "created", PWD)
    assert client.get("/api/auth/me", headers=_bearer(v1)).json()["active_sessions"] == 1
    _, v2 = _login_api(client, "created", PWD)
    assert client.get("/api/auth/me", headers=_bearer(v2)).json()["active_sessions"] == 2
    resp = client.post("/api/auth/login", json={"username": "created", "password": PWD})
    assert resp.status_code == 409 and resp.json()["detail"] == _max_sessions_msg(2)

    # Lowering the cap does not kill existing sessions; the next login is judged against N=1.
    assert client.patch("/api/admin/settings", headers=rh, json={"max_sessions_per_user": 1}).status_code == 200
    assert client.get("/api/auth/me", headers=_bearer(v1)).status_code == 200
    assert client.get("/api/auth/me", headers=_bearer(v2)).status_code == 200
    resp = client.post("/api/auth/login", json={"username": "created", "password": PWD})
    assert resp.status_code == 409 and resp.json()["detail"] == _max_sessions_msg(1)

    # With two active sessions and cap 1, revoking one still leaves the account at the cap -> login still blocked.
    resp = client.delete(f"/api/admin/sessions/{_sid(v1)}", headers=rh)
    assert resp.status_code == 200, resp.text
    assert client.get("/api/auth/me", headers=_bearer(v1)).status_code == 401
    assert client.get("/api/auth/me", headers=_bearer(v2)).status_code == 200
    resp = client.post("/api/auth/login", json={"username": "created", "password": PWD})
    assert resp.status_code == 409 and resp.json()["detail"] == _max_sessions_msg(1)

    # Revoking the remaining session drops the active count to 0 -> a fresh login succeeds (1 active).
    resp = client.post(f"/api/admin/users/{created['id']}/revoke-sessions", headers=rh)
    assert resp.status_code == 200 and resp.json()["revoked"] == 1
    assert client.get("/api/auth/me", headers=_bearer(v2)).status_code == 401
    _, v3 = _login_api(client, "created", PWD)
    assert client.get("/api/auth/me", headers=_bearer(v3)).json()["active_sessions"] == 1

    # Register auto-session with cap 1: new account may register (0 -> 1 active); its next login is blocked with N=1.
    resp = client.post("/api/auth/register", json={"username": "fresh", "password": PWD})
    assert resp.status_code == 200, resp.text
    fresh, fresh_token = resp.json()["user"], resp.json()["token"]
    me = client.get("/api/auth/me", headers=_bearer(fresh_token)).json()
    assert me["active_sessions"] == 1 and me["limits"]["max_sessions_per_user"] == 1
    resp = client.post("/api/auth/login", json={"username": "fresh", "password": PWD})
    assert resp.status_code == 409 and resp.json()["detail"] == _max_sessions_msg(1)
    assert client.get("/api/auth/me", headers=_bearer(fresh_token)).status_code == 200


# ===========================================================================
# 5. Limits + is_super exposed consistently (/auth/status, /auth/me, /sessions, admin overview)
# ===========================================================================
def test_auth_status_me_sessions_and_overview_expose_limits_and_super_flags(api_env):
    client = api_env.client
    h = _setup_roles(client)
    resp = client.patch("/api/admin/settings", headers=h.root_headers, json={"max_users": 7, "max_sessions_per_user": 4})
    assert resp.status_code == 200, resp.text

    # --- /api/auth/status ---
    status_resp = client.get("/api/auth/status")
    assert status_resp.status_code == 200
    status = status_resp.json()
    assert set(status) == {
        "needs_setup", "has_users", "allow_registration", "user_count",
        "max_users", "max_sessions_per_user", "registration_full", "version", "schema",
    }
    assert status["needs_setup"] is False and status["has_users"] is True and status["allow_registration"] is True
    assert status["user_count"] == 3 and status["max_users"] == 7 and status["max_sessions_per_user"] == 4
    assert status["registration_full"] is False
    assert status["version"] == __version__ and status["schema"] == db.SCHEMA_VERSION >= EXPECTED_SCHEMA

    # --- /api/auth/me: limits + active_sessions + is_super; current flag follows the presented token ---
    _, member_token2 = _login_api(client, "member", PWD)
    member_sid2 = _sid(member_token2)
    me_member_resp = client.get("/api/auth/me", headers=_bearer(member_token2))
    assert me_member_resp.status_code == 200
    me_member = me_member_resp.json()
    assert set(me_member) == {"user", "session", "limits", "active_sessions", "totp_enabled"}
    assert me_member["totp_enabled"] is False
    assert me_member["user"]["id"] == h.member["id"] and me_member["user"]["role"] == "user" and me_member["user"]["is_super"] is False
    assert me_member["limits"] == {"max_users": 7, "max_sessions_per_user": 4}
    assert me_member["active_sessions"] == 2
    assert me_member["session"]["current"] is True and me_member["session"]["id"] == member_sid2

    me_admin = client.get("/api/auth/me", headers=h.admin2_headers).json()
    assert me_admin["user"]["role"] == "admin" and me_admin["user"]["is_super"] is False and me_admin["user"]["status"] == "active"
    assert me_admin["limits"] == {"max_users": 7, "max_sessions_per_user": 4} and me_admin["active_sessions"] == 1
    me_super = client.get("/api/auth/me", headers=h.root_headers).json()
    assert me_super["user"]["role"] == "admin" and me_super["user"]["is_super"] is True and me_super["active_sessions"] == 1
    assert me_super["limits"] == {"max_users": 7, "max_sessions_per_user": 4}

    # --- /api/auth/sessions: item fields unchanged, new top-level limit ---
    own = client.get("/api/auth/sessions", headers=_bearer(member_token2))
    assert own.status_code == 200
    own_body = own.json()
    assert set(own_body) == {"sessions", "limit"} and own_body["limit"] == 4
    assert len(own_body["sessions"]) == 2
    assert [s["id"] for s in own_body["sessions"] if s["current"]] == [member_sid2]
    session_item_fields = {"id", "created_at", "last_seen_at", "expires_at", "revoked_at", "ip", "user_agent", "device_id", "active", "current"}
    assert all(set(s) == session_item_fields for s in own_body["sessions"])

    # --- /api/admin/users: every public user has is_super ---
    users_resp = client.get("/api/admin/users", headers=h.admin2_headers)
    assert users_resp.status_code == 200
    users = users_resp.json()["users"]
    assert all(isinstance(u.get("is_super"), bool) for u in users)
    assert {u["username"]: u["is_super"] for u in users} == {"root": True, "admin2": False, "member": False}
    assert "password_hash" not in users_resp.text

    # --- /api/admin/sessions: with_user fields gain is_super, everything else remains ---
    sessions_resp = client.get("/api/admin/sessions", headers=h.admin2_headers)
    assert sessions_resp.status_code == 200
    sbody = sessions_resp.json()
    assert sbody["total"] == 4 and len(sbody["sessions"]) == 4  # root 1 + admin2 1 + member 2
    for s in sbody["sessions"]:
        assert {"user_id", "username", "display_name", "role", "is_super", "current", "active", "id", "created_at", "expires_at"} <= set(s)
        assert isinstance(s["is_super"], bool)
        assert s["is_super"] is (s["username"] == "root")
        assert s["display_name"] and s["role"] in {"admin", "user"}
    assert sum(1 for s in sbody["sessions"] if s["current"]) == 1
    assert next(s for s in sbody["sessions"] if s["current"])["username"] == "admin2"

    # --- /api/admin/overview: viewer + stats limits/super_admins + flags in users/sessions ---
    for headers, viewer_name, viewer_is_super in (
        (h.admin2_headers, "admin2", False),
        (h.root_headers, "root", True),
    ):
        resp = client.get("/api/admin/overview", headers=headers)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["version"] == __version__ and body["schema"] == db.SCHEMA_VERSION >= EXPECTED_SCHEMA
        viewer = body["viewer"]
        assert viewer["username"] == viewer_name and viewer["role"] == "admin" and viewer["is_super"] is viewer_is_super
        assert isinstance(viewer["is_super"], bool)
        stats = body["stats"]
        assert stats["super_admins"] == 1
        assert stats["max_users"] == 7 and stats["max_sessions_per_user"] == 4
        assert stats["users_total"] == 3 and stats["users_active"] == 3 and stats["users_disabled"] == 0
        assert stats["active_sessions"] == 4 and stats["allow_registration"] is True
        assert all(isinstance(u.get("is_super"), bool) for u in body["users"])
        assert {u["username"]: u["is_super"] for u in body["users"]} == {"root": True, "admin2": False, "member": False}
        assert len(body["sessions"]) == 4
        assert all("is_super" in s and isinstance(s["is_super"], bool) for s in body["sessions"])
        assert all(s["is_super"] is False for s in body["sessions"] if s["username"] != "root")

    # --- /api/admin/settings reflects configured limits and role-dependent can_edit ---
    super_settings = client.get("/api/admin/settings", headers=h.root_headers).json()
    assert super_settings == {"allow_registration": True, "max_users": 7, "max_sessions_per_user": 4, "user_count": 3, "can_edit": True}
    assert client.get("/api/admin/settings", headers=h.admin2_headers).json() == {**super_settings, "can_edit": False}
    assert auth.count_users() == 3  # all reads only


# ===========================================================================
# 6. K-line: 300 trading days, cache metadata, API history contract
# ===========================================================================
def test_fetch_kline_defaults_to_300_days_and_requests_about_480_day_window(v37_env, monkeypatch):
    assert getattr(market_module, "KLINE_DAYS", None) == 300, "V3.7 contract: KLINE_DAYS=300"
    assert inspect.signature(market_module.fetch_kline).parameters["days"].default == 300
    assert inspect.signature(market_module.get_kline).parameters["days"].default == 300

    fixed_now = datetime(2026, 12, 27, 10, 0, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    monkeypatch.setattr(market_module, "now_cn", lambda: fixed_now)
    monkeypatch.setattr(market_module, "iso_now", lambda: fixed_now.isoformat(timespec="seconds"))
    monkeypatch.setattr(market_module.time, "sleep", lambda *_: None)

    rows = _synthetic_rows(320)  # upstream returns more than a year; fetch must trim to the requested tail
    calls: list[dict] = []

    class _FakeResponse:
        def __init__(self, text: str) -> None:
            self.text = text

        def raise_for_status(self) -> None:
            return None

    payload_text = "kline_dayqfq=" + json.dumps({"data": {"sz000001": {"qfqday": rows}}}, ensure_ascii=False)

    def fake_get(url, params=None, timeout=None, **kwargs):
        calls.append({"url": url, "params": dict(params or {}), "timeout": timeout})
        return _FakeResponse(payload_text)

    monkeypatch.setattr(market_module.requests, "get", fake_get)

    out = market_module.fetch_kline("sz000001")
    assert len(out) == 300 and out == rows[-300:], "default fetch must return the latest 300 bars"
    assert len(calls) == 1
    param = str(calls[0]["params"].get("param") or "")
    assert "sz000001" in param and "day" in param
    dates = re.findall(r"\d{4}-\d{2}-\d{2}", param)
    assert len(dates) >= 2, param
    start_date, end_date = date.fromisoformat(dates[0]), date.fromisoformat(dates[1])
    span_days = (fixed_now.date() - start_date).days
    assert 455 <= span_days <= 505, f"request window should start ~480 days before {fixed_now.date()}, got {start_date} ({span_days}d)"
    assert end_date >= fixed_now.date(), f"request window should cover the current date, got end={end_date}"

    # Explicit days still trims to that many bars from the same upstream payload.
    calls.clear()
    out_small = market_module.fetch_kline("sz000001", days=120)
    assert len(out_small) == 120 and out_small == rows[-120:]
    assert len(calls) == 1


def test_get_kline_default_300_reuses_cache_and_refetches_legacy_160_cache(v37_env, monkeypatch):
    fixed_now = datetime(2026, 12, 27, 10, 0, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    monkeypatch.setattr(market_module, "now_cn", lambda: fixed_now)
    monkeypatch.setattr(market_module, "iso_now", lambda: fixed_now.isoformat(timespec="seconds"))
    monkeypatch.setattr(market_module, "is_trading_time", lambda *args, **kwargs: False)

    rows_300 = _synthetic_rows(300)
    rows_160 = rows_300[:160]
    cache_path = market_module.STOCK_CACHE_DIR / "sz000001.json"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    # A genuine V3.6 cache: fresh, but only 160 rows and no "days" metadata.
    cache_path.write_text(
        json.dumps({"fetched_at": fixed_now.isoformat(timespec="seconds"), "symbol": "sz000001", "rows": rows_160}, ensure_ascii=False),
        encoding="utf-8",
    )

    fetch_calls: list[dict] = []

    def fake_fetch(symbol, days=300, adjust="qfq"):
        fetch_calls.append({"symbol": symbol, "days": days, "adjust": adjust})
        return rows_300[-days:]

    monkeypatch.setattr(market_module, "fetch_kline", fake_fetch)

    # Legacy 160-row cache is too short for the default 300-bar request -> refetch with days=300.
    out = market_module.get_kline("sz000001")
    assert len(out) == 300 and out == rows_300[-300:]
    assert fetch_calls == [{"symbol": "sz000001", "days": 300, "adjust": "qfq"}], fetch_calls

    cached = json.loads(cache_path.read_text(encoding="utf-8"))
    assert cached["symbol"] == "sz000001" and cached["days"] == 300, cached.keys()
    assert len(cached["rows"]) == 300 and cached["rows"] == rows_300[-300:]
    assert cached["fetched_at"] == fixed_now.isoformat(timespec="seconds")

    # A fresh cache carrying days=300 (and 300 rows) is reused without another fetch.
    again = market_module.get_kline("sz000001")
    assert len(again) == 300 and again == rows_300[-300:]
    assert fetch_calls == [{"symbol": "sz000001", "days": 300, "adjust": "qfq"}], "fresh 300-bar cache must be reused"


def test_stock_detail_returns_300_bars_and_actual_count_for_new_listing(v37_env, monkeypatch):
    rows_320 = _synthetic_rows(320)  # upstream over-returns; the detail contract still caps history at 300
    rows_120 = _synthetic_rows(120)
    calls: list[dict] = []

    def fake_get_kline(symbol, **kwargs):
        calls.append({"symbol": symbol, **kwargs})
        return rows_120 if symbol == "sz301999" else rows_320

    monkeypatch.setattr(service_module, "get_kline", fake_get_kline)
    svc = QuantService()
    fake_cache = _fake_stock_cache()
    svc.cache = fake_cache
    monkeypatch.setattr(svc, "ensure_cache", lambda: fake_cache)
    monkeypatch.setattr(svc, "build_market_payload", lambda *args, **kwargs: {"advanced": []})

    detail = svc.get_stock_detail("sh600000", clean_settings(DEFAULT_SETTINGS))
    history = detail["history"]
    assert 240 <= len(history) <= 300 and len(history) == 300, f"expected ~300 bars, got {len(history)}"
    assert [b["date"] for b in history] == sorted(b["date"] for b in history)
    assert len({b["date"] for b in history}) == 300
    assert all(set(b) == BAR_KEYS for b in history), history[0]
    assert history[0]["date"] == rows_320[-300][0] and history[-1]["date"] == rows_320[-1][0]

    source = detail["history_source"]
    assert all(token in source for token in HISTORY_SOURCE_300), source
    assert "300" in source
    assert len(calls) == 1 and calls[0]["symbol"] == "sh600000" and calls[0].get("days") == 300, calls

    # Newly listed stock: fewer than 300 bars are returned as-is (no padding/fabrication).
    detail_new = svc.get_stock_detail("sz301999", clean_settings(DEFAULT_SETTINGS))
    hist_new = detail_new["history"]
    assert len(hist_new) == 120
    assert [b["date"] for b in hist_new] == sorted(b["date"] for b in hist_new)
    assert hist_new[0]["date"] == rows_120[0][0] and hist_new[-1]["date"] == rows_120[-1][0]
    assert all(set(b) == BAR_KEYS for b in hist_new)
    assert calls[-1]["symbol"] == "sz301999" and calls[-1].get("days") == 300


def test_api_stock_endpoint_returns_300_bars_history_source_and_actual_count(api_env, monkeypatch):
    client = api_env.client
    _admin, admin_token = _register_api(client, "root", display_name="Root")
    headers = _bearer(admin_token)

    rows_320 = _synthetic_rows(320)  # upstream over-returns; /api/stock must cap at the latest 300 bars
    rows_120 = _synthetic_rows(120)
    calls: list[dict] = []

    def fake_get_kline(symbol, **kwargs):
        calls.append({"symbol": symbol, **kwargs})
        return rows_120 if symbol == "sz301999" else rows_320

    monkeypatch.setattr(service_module, "get_kline", fake_get_kline)
    svc = service_module.get_service()
    fake_cache = _fake_stock_cache()
    svc.cache = fake_cache
    monkeypatch.setattr(svc, "ensure_cache", lambda: fake_cache)
    monkeypatch.setattr(svc, "build_market_payload", lambda *args, **kwargs: {"advanced": []})

    # K-line history is available to any logged-in user (not admin-only).
    assert client.get("/api/stock/600000").status_code == 401

    resp = client.get("/api/stock/600000", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    history = body["history"]
    assert 240 <= len(history) <= 300 and len(history) == 300, f"expected ~300 bars, got {len(history)}"
    assert [b["date"] for b in history] == sorted(b["date"] for b in history)
    assert len({b["date"] for b in history}) == 300
    assert all(set(b) == BAR_KEYS for b in history), history[0]
    assert history[0]["date"] == rows_320[-300][0] and history[-1]["date"] == rows_320[-1][0]
    source = body["history_source"]
    assert all(token in source for token in HISTORY_SOURCE_300), source
    assert "300" in source
    assert calls and calls[0]["symbol"] == "sh600000" and calls[0].get("days") == 300, calls

    # Newly listed stock returns its actual 120 bars, ascending, with the same bar shape.
    resp = client.get("/api/stock/301999", headers=headers)
    assert resp.status_code == 200, resp.text
    hist_new = resp.json()["history"]
    assert len(hist_new) == 120
    assert [b["date"] for b in hist_new] == sorted(b["date"] for b in hist_new)
    assert all(set(b) == BAR_KEYS for b in hist_new)
    assert calls[-1]["symbol"] == "sz301999" and calls[-1].get("days") == 300

    # Symbol validation is unchanged.
    assert client.get("/api/stock/not-a-stock", headers=headers).status_code == 400


def test_deep_chip_model_still_uses_only_the_latest_160_bars(v37_env):
    """Contract §1.4: the chip / main-cost model keeps its 160-day window even though charts now use 300 bars."""

    rows = _synthetic_rows(300)
    full = pd.DataFrame(rows, columns=["date", "open", "close", "high", "low", "volume"])
    recent_160 = full.tail(160).reset_index(drop=True)
    full_result = deep_engine.compute_chip_and_cost(full, [], 12.0)
    recent_result = deep_engine.compute_chip_and_cost(recent_160, [], 12.0)
    assert full_result == recent_result, "bars older than the latest 160 must not influence the chip/cost model"
    assert full_result.get("available") is True


# ===========================================================================
# 7. Local recovery scripts (run exactly as documented: repo root, no PYTHONPATH)
# ===========================================================================
def test_scripts_set_super_admin_cli_works_from_repo_root_without_pythonpath(v37_env):
    root, _ = auth.register_user("root", PWD)
    admin2, _ = auth.register_user("admin2", PWD, role="admin", created_by=root["id"], actor=root)
    member, _ = auth.register_user("member", PWD)
    assert member["role"] == "user"
    data_dir = str(v37_env.data_dir)

    # An ordinary member is not an eligible target: non-zero exit, no flag change.
    bad = _run_script("set_super_admin.py", "--username", "member", "--data-dir", data_dir)
    assert bad.returncode == 1, (bad.stdout, bad.stderr)
    assert "转移失败" in bad.stdout, (bad.stdout, bad.stderr)
    assert auth.get_user(root["id"])["is_super"] is True
    assert auth.get_user(admin2["id"])["is_super"] is False

    # Documented invocation (no PYTHONPATH) imports quantdesk via the script's own sys.path fix and uses --data-dir.
    ok = _run_script("set_super_admin.py", "--username", "admin2", "--data-dir", data_dir)
    assert ok.returncode == 0, (ok.stdout, ok.stderr)
    assert "admin2" in ok.stdout and "超级管理员" in ok.stdout, (ok.stdout, ok.stderr)
    moved = auth.get_user(admin2["id"])
    assert moved["role"] == "admin" and moved["is_super"] is True
    old = auth.get_user(root["id"])
    assert old["role"] == "admin" and old["is_super"] is False
    assert _count("SELECT COUNT(*) FROM users WHERE super_admin=1") == 1


def test_scripts_reset_admin_password_cli_works_non_interactively_with_password_flag(v37_env):
    root, _ = auth.register_user("root", PWD)
    admin2, _ = auth.register_user("admin2", PWD, role="admin", created_by=root["id"], actor=root)
    member, _ = auth.register_user("member", PWD)
    t_root, _ = auth.create_session(root["id"])
    t_admin2, _ = auth.create_session(admin2["id"])
    t_member, _ = auth.create_session(member["id"])
    data_dir = str(v37_env.data_dir)

    # Ordinary members are refused by the recovery script; their password and session survive.
    bad = _run_script("reset_admin_password.py", "--username", "member", "--password", PWD2, "--data-dir", data_dir)
    assert bad.returncode == 1, (bad.stdout, bad.stderr)
    assert "重置失败" in bad.stdout, (bad.stdout, bad.stderr)
    assert auth.authenticate("member", PWD)["id"] == member["id"]
    assert auth.get_session_user(t_member) is not None

    # Non-interactive documented invocation: --password + --data-dir, no PYTHONPATH.
    ok = _run_script("reset_admin_password.py", "--username", "admin2", "--password", PWD2, "--data-dir", data_dir)
    assert ok.returncode == 0, (ok.stdout, ok.stderr)
    assert "admin2" in ok.stdout and "重置" in ok.stdout, (ok.stdout, ok.stderr)
    with pytest.raises(auth.AuthUnauthorizedError):
        auth.authenticate("admin2", PWD)
    assert auth.authenticate("admin2", PWD2)["id"] == admin2["id"]
    assert auth.get_session_user(t_admin2) is None  # every old session of the target is revoked

    # Unrelated accounts are untouched.
    assert auth.get_session_user(t_root) is not None and auth.authenticate("root", PWD)["is_super"] is True
    assert auth.get_session_user(t_member) is not None
