"""V3.6 regression tests: accounts, sessions, per-user isolation and admin APIs.

Everything runs offline and deterministically:

* Every test gets its own ``tmp_path`` SQLite database (``db.DB_PATH``) and its
  own data directory for ``settings.json`` / ``ai_latest.json`` / market cache.
* The FastAPI app is exercised through ``TestClient`` with the market and
  automation background workers replaced by no-ops, ``QuantService.refresh``
  and the simulation market loader booby-trapped, and ``llm_status`` /
  ``network_info`` stubbed. No real ``data/quant`` file or real DB is touched.
* Expiry/touch logic uses a frozen clock injected into ``quantdesk.auth``; no
  test sleeps.

Coverage map (see also the module-level lists in the task):
    passwords / usernames / bootstrap / registration switch
    legacy conversations + settings claim by the first admin
    sessions (hash-at-rest, TTL, expiry, touch throttle, revocation, logout)
    password change + admin password reset
    admin lifecycle (list counts/search, update, self guards, last admin,
    deleting a disabled admin, cascade delete)
    allow_registration persistence + admin event log
    AI conversation / briefing isolation at service and API layers
    API permission matrix + admin overview
    schema v9 (fresh DB and migration from a v8 DB)
    optional server access-token layer combined with per-user sessions
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from quantdesk import auth
from quantdesk import config as config_module
from quantdesk import db
from quantdesk import main as main_module
from quantdesk import service as service_module
from quantdesk import simulation as simulation_module
from quantdesk.config import DEFAULT_SETTINGS
from quantdesk.service import QuantService, clean_settings

SHANGHAI = timezone(timedelta(hours=8))
PWD = "Qd!TestPass#2026"
PWD2 = "Qd!NewPass#2027"
PWD3 = "Qd!ThirdPass#2028"


# ---------------------------------------------------------------------------
# Helpers: clock, fixtures, DB seeding, API registration
# ---------------------------------------------------------------------------
class _Clock:
    """Frozen wall clock for ``quantdesk.auth`` (no sleeping, no real time)."""

    def __init__(self, start: datetime | None = None) -> None:
        self.now = start or datetime(2026, 12, 27, 10, 0, 0, tzinfo=SHANGHAI)

    def now_cn(self) -> datetime:
        return self.now

    def iso_now(self) -> str:
        return self.now.isoformat(timespec="seconds")

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


def _freeze_auth_clock(monkeypatch: pytest.MonkeyPatch, clock: _Clock) -> None:
    monkeypatch.setattr(auth, "now_cn", clock.now_cn)
    monkeypatch.setattr(auth, "iso_now", clock.iso_now)


def _llm_stub() -> dict:
    return {"provider": "test", "model": "stub-model", "model_display": "Stub Model", "connected": False}


@pytest.fixture()
def auth_env(tmp_path, monkeypatch):
    """Temp DB + temp service data paths; safe for pure auth/service-layer tests."""

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    db_path = tmp_path / "v36_auth.db"
    monkeypatch.setattr(db, "DB_PATH", db_path)
    # service.py binds these paths by value at import time; redirect every one of them.
    monkeypatch.setattr(service_module, "AI_CACHE_PATH", data_dir / "ai_latest.json")
    monkeypatch.setattr(service_module, "MARKET_CACHE_PATH", data_dir / "market_cache.json")
    monkeypatch.setattr(service_module, "SETTINGS_PATH", data_dir / "settings.json")
    # Avoid reading real LLM config / DSH credentials from get_ai_conversation().
    monkeypatch.setattr(service_module, "llm_status", _llm_stub)
    db.init_db()
    return SimpleNamespace(
        tmp_path=tmp_path,
        data_dir=data_dir,
        db_path=db_path,
        settings_path=data_dir / "settings.json",
        ai_cache=data_dir / "ai_latest.json",
        market_cache=data_dir / "market_cache.json",
        llm=_llm_stub,
    )


def _noop_worker(stop_event) -> None:  # noqa: ARG001 - lifespan worker signature
    return None


@pytest.fixture()
def api_env(auth_env, monkeypatch):
    """``TestClient`` bound to the temp DB, with every network/background path stubbed."""

    app_data = auth_env.tmp_path / "app_data"
    app_data.mkdir()
    # strategy_lab.load_universe() reads config.DATA_DIR; main.network_info() reads main.DATA_DIR.
    monkeypatch.setattr(config_module, "DATA_DIR", app_data)
    monkeypatch.setattr(main_module, "DATA_DIR", app_data)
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
    monkeypatch.setattr(main_module, "llm_status", auth_env.llm)
    # Lifespan starts these two threads; both become immediate no-ops so no refresh/automation runs.
    monkeypatch.setattr(main_module, "_bg_worker", _noop_worker)
    monkeypatch.setattr(main_module, "_automation_worker", _noop_worker)
    monkeypatch.setattr(main_module, "_sim_review_worker", _noop_worker)

    def _forbidden_refresh(self, *, force: bool = False):  # noqa: ARG001
        raise AssertionError("QuantService.refresh must not be called by auth/admin tests")

    def _forbidden_market_load():
        raise AssertionError("simulation._features_for_simulation must not be called by auth/admin tests")

    monkeypatch.setattr(service_module.QuantService, "refresh", _forbidden_refresh)
    monkeypatch.setattr(simulation_module, "_features_for_simulation", _forbidden_market_load)

    # Fresh service singleton reading only the temp data dir; access token must not leak in from the host env.
    monkeypatch.setattr(service_module, "_SERVICE", None)
    monkeypatch.delenv("QUANTDESK_ACCESS_TOKEN", raising=False)
    # Register/login throttles are process-global and keyed by client IP; reset them per test.
    main_module._AUTH_THROTTLE.clear()
    with TestClient(main_module.app) as client:
        yield SimpleNamespace(client=client, env=auth_env, data_dir=app_data, main=main_module)
    main_module._AUTH_THROTTLE.clear()


def _make_user(username: str, password: str = PWD, display_name: str | None = None, **kwargs) -> dict:
    user, _bootstrap = auth.register_user(username, password, display_name, **kwargs)
    return user


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _register_api(client: TestClient, username: str, password: str = PWD, display_name: str | None = None, headers: dict | None = None):
    payload: dict = {"username": username, "password": password}
    if display_name is not None:
        payload["display_name"] = display_name
    resp = client.post("/api/auth/register", json=payload, headers=headers or {})
    assert resp.status_code == 200, f"register {username!r} failed: {resp.status_code} {resp.text}"
    data = resp.json()
    return data["user"], data["token"]


def _login_api(client: TestClient, username: str, password: str = PWD, headers: dict | None = None):
    resp = client.post("/api/auth/login", json={"username": username, "password": password}, headers=headers or {})
    assert resp.status_code == 200, f"login {username!r} failed: {resp.status_code} {resp.text}"
    data = resp.json()
    return data["user"], data["token"]


def _sid(token: str) -> str:
    """Resolve a raw session token to its DB session id (uses the real auth lookup)."""

    info = auth.get_session_user(token)
    assert info is not None, "expected a valid session token"
    return info["session"]["id"]


def _count(sql: str, params: tuple = ()) -> int:
    with db.read_conn() as conn:
        return int(conn.execute(sql, params).fetchone()[0])


def _seed_conversation(
    conv_id: str,
    owner: str,
    title: str,
    *,
    pinned: int = 0,
    created_at: str = "2026-12-26T09:00:00+08:00",
) -> None:
    with db.write_conn() as conn:
        conn.execute(
            "INSERT INTO ai_conversations(id,user_id,title,model,model_display,pinned,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
            (conv_id, owner, title, "legacy-model", "Legacy Model", 1 if pinned else 0, created_at, created_at),
        )


def _insert_message(
    conversation_id: str,
    role: str,
    content: str,
    *,
    kind: str = "followup",
    created_at: str = "2026-12-27T10:00:00+08:00",
) -> None:
    with db.write_conn() as conn:
        conn.execute(
            "INSERT INTO ai_messages(conversation_id,role,content,kind,meta_json,created_at) VALUES (?,?,?,?,?,?)",
            (conversation_id, role, content, kind, "{}", created_at),
        )


def _legacy_record(report_id: str, analysis: str, *, created_at: str = "2026-12-26T09:00:00+08:00") -> dict:
    return {
        "id": report_id,
        "created_at": created_at,
        "market_fetched_at": "2026-12-26T08:00:00+08:00",
        "analysis": analysis,
        "provider": "legacy",
        "model": "legacy-model",
        "model_display": "Legacy Model",
        "elapsed_seconds": 1.25,
        "usage": {"input_tokens": 10, "output_tokens": 5},
        "source_note": "",
    }


# ===========================================================================
# 1. Password hashing, username policy, first-admin bootstrap, registration
# ===========================================================================
def test_password_hashing_uses_salted_pbkdf2_and_rejects_malformed_hashes(auth_env):
    assert auth.PBKDF2_ITERATIONS >= 240_000

    salt = bytes(range(16))
    first = auth._hash_password("CorrectHorse#36", salt=salt, iterations=2_000)
    again = auth._hash_password("CorrectHorse#36", salt=salt, iterations=2_000)
    assert first == again  # same salt + password => deterministic
    assert first.startswith(f"pbkdf2_sha256$2000${salt.hex()}$")
    assert auth.verify_password("CorrectHorse#36", first) is True
    assert auth.verify_password("CorrectHorse#37", first) is False

    # Random per-call salts: the same password never produces the same stored hash.
    h1 = auth._hash_password("SameSecret#36", iterations=2_000)
    h2 = auth._hash_password("SameSecret#36", iterations=2_000)
    assert h1 != h2 and h1.startswith("pbkdf2_sha256$2000$") and h2.startswith("pbkdf2_sha256$2000$")
    assert auth.verify_password("SameSecret#36", h1) is True
    assert auth.verify_password("SameSecret#36", h2) is True

    # Real registrations use the production iteration count; only the salted hash is stored.
    user, _ = auth.register_user("hashuser", PWD)
    with db.read_conn() as conn:
        stored = conn.execute("SELECT password_hash FROM users WHERE id=?", (user["id"],)).fetchone()["password_hash"]
    assert stored.startswith(f"pbkdf2_sha256${auth.PBKDF2_ITERATIONS}$")
    assert PWD not in stored and user["username"] not in stored
    assert auth.verify_password(PWD, stored) is True
    assert auth.verify_password("Wrong" + PWD, stored) is False
    assert auth.verify_password("", stored) is False

    for malformed in (
        None,
        "",
        "garbage",
        "pbkdf2_sha256$not-an-int$aa$bb",
        "pbkdf2_sha256$1000$deadbeef",
        "md5$1000$aa$bb",
        "pbkdf2_sha256$1000$zz$bb",
        "pbkdf2_sha256$1000$00$zz",
        "pbkdf2_sha256$1000$00$00",
    ):
        assert auth.verify_password(PWD, malformed) is False, malformed


def test_username_and_password_validation_rejects_bad_input_before_creating_accounts(auth_env):
    assert auth.normalize_username("  alice  ") == "alice"
    assert auth.normalize_username("张三-A_1.2") == "张三-A_1.2"
    assert auth.normalize_username("a" * 32) == "a" * 32

    for bad in ("", "   ", None, "a", "a" * 33, "bad name", "bad/name", "bad@name", "bad:name", "a\tb", "😀😀"):
        with pytest.raises(auth.AuthValidationError):
            auth.normalize_username(bad)

    with pytest.raises(auth.AuthValidationError):
        auth.register_user("x", PWD)  # username too short
    with pytest.raises(auth.AuthValidationError):
        auth.register_user("validuser", PWD + "x" * 60)  # password longer than 72 chars
    for bad_password in ("short", "12345678", "Password", "qwerty123", "admin123"):
        with pytest.raises(auth.AuthValidationError):
            auth.register_user("validuser", bad_password)
    with pytest.raises(auth.AuthValidationError):
        auth.register_user("validuser", "ValidUser")  # may not equal the username
    assert auth.count_users() == 0  # nothing above reached the DB

    user, bootstrap = auth.register_user("validuser", PWD, display_name="  显示   名称  ")
    assert bootstrap is True and user["role"] == "admin"
    assert user["display_name"] == "显示 名称"  # surrounding spaces collapsed/trimmed
    long_name = _make_user("longname", display_name="很长的显示名称" * 8)
    assert len(long_name["display_name"]) <= 32
    assert auth.count_users() == 2


def test_first_account_bootstraps_admin_and_second_registration_is_user(auth_env):
    assert auth.auth_status() == {
        "needs_setup": True, "has_users": False, "allow_registration": True, "user_count": 0,
        "max_users": 20, "max_sessions_per_user": 3, "registration_full": False,
    }

    # Even when the caller asks for role="user", the first account always becomes admin.
    admin, bootstrap = auth.register_user("RootAdmin", PWD, role="user")
    assert bootstrap is True and admin["role"] == "admin" and admin["status"] == "active"
    assert admin["display_name"] == "RootAdmin" and admin["id"].startswith("usr_")
    assert "password_hash" not in admin
    assert auth.auth_status() == {
        "needs_setup": False, "has_users": True, "allow_registration": True, "user_count": 1,
        "max_users": 20, "max_sessions_per_user": 3, "registration_full": False,
    }

    alice, alice_bootstrap = auth.register_user("alice", PWD)
    assert alice_bootstrap is False and alice["role"] == "user" and alice["display_name"] == "alice"

    bob, bob_bootstrap = auth.register_user("bob", PWD, "Bob", role="admin", created_by=admin["id"])
    assert bob_bootstrap is False and bob["role"] == "admin" and bob["display_name"] == "Bob"
    with db.read_conn() as conn:
        assert conn.execute("SELECT created_by FROM users WHERE id=?", (bob["id"],)).fetchone()["created_by"] == admin["id"]

    assert auth.count_users() == 3
    users = auth.list_users()
    assert [u["username"] for u in users][0] == "RootAdmin"  # admins sort first
    assert {u["username"] for u in users} == {"RootAdmin", "alice", "bob"}
    assert all("password_hash" not in u for u in users)
    assert auth.get_user(admin["id"])["username"] == "RootAdmin"
    assert auth.get_user("usr_missing") is None


def test_self_registration_toggle_and_admin_creation_bypass(auth_env):
    admin, _ = auth.register_user("root", PWD)
    assert auth.allow_registration() is True

    assert auth.set_allow_registration(False) is False
    assert auth.allow_registration() is False
    assert auth.get_system_setting("allow_registration") == "0"
    assert auth.auth_status()["allow_registration"] is False

    with pytest.raises(auth.AuthForbiddenError) as excinfo:
        auth.register_user("selfserve", PWD)
    assert excinfo.value.status_code == 403
    assert auth.count_users() == 1

    # Admin-created accounts bypass the self-registration switch and may be admins.
    created, bootstrap = auth.register_user("byadmin", PWD, role="admin", created_by=admin["id"])
    assert bootstrap is False and created["role"] == "admin"
    with db.read_conn() as conn:
        assert conn.execute("SELECT created_by FROM users WHERE id=?", (created["id"],)).fetchone()["created_by"] == admin["id"]

    assert auth.set_allow_registration(True) is True
    assert auth.allow_registration() is True
    assert auth.get_system_setting("allow_registration") == "1"
    self_user, bootstrap = auth.register_user("selfserve", PWD)
    assert bootstrap is False and self_user["role"] == "user"


def test_duplicate_username_conflict_is_case_insensitive(auth_env):
    admin = _make_user("root")
    alice = _make_user("Alice")

    for duplicate in ("alice", "ALICE", "  aLiCe  ", "Alice"):
        with pytest.raises(auth.AuthConflictError) as excinfo:
            auth.register_user(duplicate, PWD)
        assert excinfo.value.status_code == 409
    with pytest.raises(auth.AuthConflictError):
        auth.register_user("aLiCe", PWD, created_by=admin["id"])

    assert auth.count_users() == 2
    assert [u["username"] for u in auth.list_users()].count("Alice") == 1
    # Login itself is case-insensitive for ASCII usernames and resolves to the stored account.
    assert auth.authenticate("ALICE", PWD)["id"] == alice["id"]


# ===========================================================================
# 2. Legacy data claim by the first admin
# ===========================================================================
def test_first_admin_claims_legacy_conversations_and_settings(auth_env):
    legacy_settings = {
        "capital": 234567.0,
        "max_position_pct": 33.0,
        "max_positions": 7,
        "risk_per_trade_pct": 1.5,
        "reward_risk_ratio": 3.0,
        "min_score": 72.0,
    }
    auth_env.settings_path.write_text(json.dumps(legacy_settings), encoding="utf-8")

    # Pre-V3.6 rows carry user_id='' (or NULL); one unrelated owner must never be stolen.
    _seed_conversation("conv_legacy_1", "", "旧对话一", pinned=1, created_at="2026-12-26T09:00:00+08:00")
    _seed_conversation("conv_legacy_2", "", "旧对话二", created_at="2026-12-26T10:00:00+08:00")
    _seed_conversation("conv_foreign", "usr_owned_elsewhere", "别人的对话", created_at="2026-12-26T11:00:00+08:00")
    _insert_message("conv_legacy_1", "assistant", "旧简报", kind="briefing")
    _insert_message("conv_legacy_1", "user", "旧追问")
    _insert_message("conv_legacy_2", "assistant", "旧简报二", kind="briefing")
    _insert_message("conv_foreign", "assistant", "外部数据", kind="briefing")

    before = auth.overview_counts()
    assert before["conversations_total"] == 3 and before["messages_total"] == 4
    assert before["unowned_conversations"] == 2 and before["users_total"] == 0

    admin, bootstrap = auth.register_user("Boss", PWD, "老板")
    assert bootstrap is True and admin["role"] == "admin"

    with db.read_conn() as conn:
        owners = {r["id"]: r["user_id"] for r in conn.execute("SELECT id,user_id FROM ai_conversations").fetchall()}
        message_count = int(conn.execute("SELECT COUNT(*) FROM ai_messages").fetchone()[0])
        settings_row = conn.execute("SELECT settings_json FROM user_settings WHERE user_id=?", (admin["id"],)).fetchone()
    assert owners == {
        "conv_legacy_1": admin["id"],
        "conv_legacy_2": admin["id"],
        "conv_foreign": "usr_owned_elsewhere",
    }
    assert message_count == 4  # claiming only re-owns rows; messages are preserved
    assert settings_row is not None

    expected_legacy = clean_settings(legacy_settings)
    assert auth.get_user_settings(admin["id"]) == expected_legacy
    assert auth.get_user_settings(None) == expected_legacy  # legacy single-user read path still reads settings.json

    # Admin conversation history contains the claimed legacy conversations, not the foreign one.
    svc = QuantService()
    listed = svc.list_ai_conversations(user_id=admin["id"])
    assert [c["id"] for c in listed] == ["conv_legacy_1", "conv_legacy_2"]  # pinned first, then updated_at desc
    by_id = {c["id"]: c for c in listed}
    assert by_id["conv_legacy_1"]["message_count"] == 2 and by_id["conv_legacy_1"]["pinned"] is True
    assert by_id["conv_legacy_2"]["message_count"] == 1

    # A new account starts with default settings and an empty history, and does not read the legacy settings file.
    bob, bob_bootstrap = auth.register_user("bob", PWD)
    assert bob_bootstrap is False and bob["role"] == "user"
    assert auth.get_user_settings(bob["id"]) == clean_settings(DEFAULT_SETTINGS)
    assert auth.get_user_settings(bob["id"]) != expected_legacy
    with db.read_conn() as conn:
        assert conn.execute("SELECT 1 FROM user_settings WHERE user_id=?", (bob["id"],)).fetchone() is None
    assert svc.list_ai_conversations(user_id=bob["id"]) == []

    after = auth.overview_counts()
    assert after["unowned_conversations"] == 0
    assert after["conversations_total"] == 3 and after["messages_total"] == 4 and after["admins"] == 1

    # Bootstrap itself is audited.
    events = auth.list_admin_events()
    bootstrap_events = [e for e in events if e["action"] == "admin.bootstrap"]
    assert len(bootstrap_events) == 1
    assert bootstrap_events[0]["actor_username"] == "Boss" and bootstrap_events[0]["target_username"] == "Boss"
    assert bootstrap_events[0]["detail"] == {"claimed_legacy": True}
    assert all(e["action"] != "admin.bootstrap" for e in events[1:])


# ===========================================================================
# 3. Sessions: hash-at-rest, TTL, expiry, touch throttle, revocation
# ===========================================================================
def test_session_token_is_opaque_hashed_and_ttl_is_30_days(auth_env, monkeypatch):
    clock = _Clock()
    _freeze_auth_clock(monkeypatch, clock)
    admin = _make_user("root")
    assert auth.SESSION_DAYS == 30

    token, session = auth.create_session(admin["id"], user_agent="pytest-agent/1.0", ip="10.0.0.9")
    assert isinstance(token, str) and len(token) >= 32
    assert token != session["id"]
    assert session["id"].startswith("sess_") and session["active"] is True and session["current"] is True
    assert session["created_at"] == "2026-12-27T10:00:00+08:00"
    assert session["expires_at"] == "2027-01-26T10:00:00+08:00"  # exactly 30 days later
    assert session["last_seen_at"] == session["created_at"]
    assert session["ip"] == "10.0.0.9" and session["user_agent"] == "pytest-agent/1.0"
    assert session["revoked_at"] is None

    # Only the SHA-256 digest of the token is stored; the raw bearer token is never persisted.
    with db.read_conn() as conn:
        row = conn.execute("SELECT * FROM user_sessions WHERE id=?", (session["id"],)).fetchone()
    expected_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    assert row["token_hash"] == expected_hash
    assert row["token_hash"] != token and token not in row["token_hash"] and row["user_id"] == admin["id"]

    info = auth.get_session_user(token)
    assert info is not None
    assert info["user"]["id"] == admin["id"] and info["user"]["role"] == "admin" and info["user"]["username"] == "root"
    assert info["session"]["id"] == session["id"] and info["session"]["active"] is True and info["session"]["current"] is True

    for bad_token in (None, "", "   ", token + "x", token[:-1], "not-a-token"):
        assert auth.get_session_user(bad_token) is None

    # V3.9.1 sliding sessions: while >=15 days remain, use does not change expires_at.
    clock.advance(days=14, hours=23, minutes=59, seconds=59)  # 15 days + 1 second left
    info = auth.get_session_user(token)
    assert info is not None and info["session"]["expires_at"] == "2027-01-26T10:00:00+08:00"
    # Once fewer than 15 days remain, the next successful lookup extends to now + 30 days.
    clock.advance(seconds=2)
    info = auth.get_session_user(token)
    assert info is not None
    renewed_expiry = (clock.now + timedelta(days=30)).isoformat(timespec="seconds")
    assert info["session"]["expires_at"] == renewed_expiry
    with db.read_conn() as conn:
        stored = conn.execute("SELECT expires_at FROM user_sessions WHERE id=?", (session["id"],)).fetchone()
    assert stored["expires_at"] == renewed_expiry
    # Past the original expiry the renewed token is still valid; at exactly 15 days remaining it is
    # not extended again. After 30 idle days from the renewal, the session expires for real.
    clock.advance(days=15)
    info = auth.get_session_user(token)
    assert info is not None and info["session"]["expires_at"] == renewed_expiry
    clock.advance(days=15, seconds=2)
    assert auth.get_session_user(token) is None


def test_expired_sessions_are_excluded_from_lists_and_cleaned_on_new_login(auth_env, monkeypatch):
    clock = _Clock()
    _freeze_auth_clock(monkeypatch, clock)
    admin = _make_user("root")

    token1, s1 = auth.create_session(admin["id"])
    clock.advance(hours=1)
    token2, s2 = auth.create_session(admin["id"])
    assert len(auth.list_own_sessions(admin["id"], s1["id"])) == 2
    assert len(auth.list_admin_sessions(s1["id"])) == 2

    # t0 + 30d + 59m59s: s1 is already expired, s2 still has one second left.
    clock.advance(days=30, seconds=-1)
    assert auth.get_session_user(token1) is None
    # Do not call get_session_user(token2) here: V3.9.1 sliding renewal would extend its last
    # second. Listing sessions is read-only and proves it is still active.

    own = auth.list_own_sessions(admin["id"], s2["id"])
    assert [s["id"] for s in own] == [s2["id"]]
    assert own[0]["current"] is True and own[0]["active"] is True
    admin_view = auth.list_admin_sessions(s1["id"])
    assert [s["id"] for s in admin_view] == [s2["id"]]
    assert admin_view[0]["current"] is False and admin_view[0]["active"] is True

    clock.advance(seconds=2)
    assert auth.get_session_user(token2) is None
    assert auth.list_own_sessions(admin["id"]) == []
    assert auth.list_admin_sessions() == []

    # Issuing a new session deletes this user's expired/revoked rows.
    token3, s3 = auth.create_session(admin["id"])
    with db.read_conn() as conn:
        ids = [r["id"] for r in conn.execute("SELECT id FROM user_sessions WHERE user_id=?", (admin["id"],)).fetchall()]
    assert ids == [s3["id"]]
    assert auth.get_session_user(token3) is not None


def test_session_revocation_is_scoped_and_logout_revokes_only_presented_token(auth_env):
    admin = _make_user("root")
    alice = _make_user("alice")
    t_admin, s_admin = auth.create_session(admin["id"])
    t_a1, s_a1 = auth.create_session(alice["id"])
    t_a2, s_a2 = auth.create_session(alice["id"])

    # Alice cannot revoke the admin's active session, nor revoke by an unknown/foreign id.
    assert auth.revoke_own_session(alice["id"], s_admin["id"]) is False
    assert auth.revoke_own_session(alice["id"], "sess_missing") is False
    assert auth.get_session_user(t_admin) is not None
    assert auth.get_session_user(t_a1) is not None and auth.get_session_user(t_a2) is not None

    assert auth.revoke_session_by_token(t_admin) is True
    assert auth.get_session_user(t_admin) is None
    assert auth.revoke_session_by_token(t_admin) is False  # already revoked

    assert auth.revoke_own_session(alice["id"], s_a1["id"]) is True
    assert auth.get_session_user(t_a1) is None and auth.get_session_user(t_a2) is not None

    # Admin-level single-session revocation by id never touches the admin's own session.
    t_admin2, s_admin2 = auth.create_session(admin["id"])
    assert auth.revoke_admin_session(s_a1["id"]) is False  # already revoked
    assert auth.revoke_admin_session(s_a2["id"]) is True
    assert auth.revoke_admin_session("sess_missing") is False
    assert auth.get_session_user(t_a2) is None
    assert auth.get_session_user(t_admin2) is not None

    # Bulk revoke returns the number of sessions that were active for that user only.
    t_a3, _ = auth.create_session(alice["id"])
    t_a4, _ = auth.create_session(alice["id"])
    assert auth.revoke_user_sessions(alice["id"]) == 2
    assert auth.revoke_user_sessions(alice["id"]) == 0
    assert auth.get_session_user(t_a3) is None and auth.get_session_user(t_a4) is None
    assert auth.get_session_user(t_admin2) is not None
    assert auth.revoke_session_by_token("") is False and auth.revoke_session_by_token(None) is False


def test_list_own_and_admin_sessions_current_flags(auth_env):
    admin = _make_user("root")
    alice = _make_user("alice")
    bob = _make_user("bob")

    t_a1, s_a1 = auth.create_session(admin["id"], user_agent="ua-a1", ip="10.0.0.1")
    t_a2, s_a2 = auth.create_session(admin["id"], user_agent="ua-a2", ip="10.0.0.2")
    t_b1, s_b1 = auth.create_session(alice["id"])
    t_b2, s_b2 = auth.create_session(alice["id"])
    t_c1, s_c1 = auth.create_session(bob["id"])
    assert auth.revoke_session_by_token(t_b2) is True
    with db.write_conn() as conn:
        conn.execute("UPDATE user_sessions SET expires_at=? WHERE id=?", ("2000-01-01T00:00:00+08:00", s_c1["id"]))

    # Own-session list: active sessions of this user only, with exactly the requested one flagged current.
    own = auth.list_own_sessions(admin["id"], s_a2["id"])
    assert {s["id"] for s in own} == {s_a1["id"], s_a2["id"]}
    assert [s["id"] for s in own if s["current"]] == [s_a2["id"]]
    assert all(s["active"] is True for s in own)
    own_alice = auth.list_own_sessions(alice["id"], s_b1["id"])
    assert [s["id"] for s in own_alice] == [s_b1["id"]] and own_alice[0]["current"] is True
    assert auth.list_own_sessions(bob["id"]) == []  # only an expired, revoked-by-time session
    assert auth.list_own_sessions(admin["id"]) and all(s["current"] is False for s in auth.list_own_sessions(admin["id"]))

    # Admin listing: every active session across users, enriched with user info; revoked/expired are excluded.
    all_sessions = auth.list_admin_sessions(s_a1["id"])
    assert {s["id"] for s in all_sessions} == {s_a1["id"], s_a2["id"], s_b1["id"]}
    assert [s["id"] for s in all_sessions if s["current"]] == [s_a1["id"]]
    by_id = {s["id"]: s for s in all_sessions}
    assert by_id[s_b1["id"]]["user_id"] == alice["id"] and by_id[s_b1["id"]]["username"] == "alice"
    assert by_id[s_b1["id"]]["role"] == "user" and by_id[s_b1["id"]]["active"] is True
    assert by_id[s_a1["id"]]["username"] == "root" and by_id[s_a1["id"]]["role"] == "admin"
    assert all(s["current"] is (s["id"] == s_a1["id"]) for s in all_sessions)
    assert all(s["id"] not in {s_b2["id"], s_c1["id"]} for s in all_sessions)
    assert {s["id"] for s in auth.list_own_sessions(alice["id"])} == {s_b1["id"]}  # never another user's sessions


def test_disabling_user_invalidates_existing_sessions(auth_env):
    admin = _make_user("root")
    alice = _make_user("alice")
    t1, s1 = auth.create_session(alice["id"])
    t2, s2 = auth.create_session(alice["id"])
    t_admin, s_admin = auth.create_session(admin["id"])

    updated = auth.update_user(admin, alice["id"], status="disabled")
    assert updated["status"] == "disabled"
    with db.read_conn() as conn:
        rows = conn.execute("SELECT id, revoked_at FROM user_sessions WHERE user_id=?", (alice["id"],)).fetchall()
    assert {r["id"] for r in rows} == {s1["id"], s2["id"]}
    assert all(r["revoked_at"] for r in rows)

    assert auth.get_session_user(t1) is None and auth.get_session_user(t2) is None
    assert auth.list_own_sessions(alice["id"]) == []
    assert {s["id"] for s in auth.list_admin_sessions()} == {s_admin["id"]}
    assert auth.get_session_user(t_admin) is not None
    assert next(u for u in auth.list_users() if u["id"] == alice["id"])["active_sessions"] == 0
    with pytest.raises(auth.AuthForbiddenError) as excinfo:
        auth.authenticate("alice", PWD)
    assert excinfo.value.status_code == 403

    # Defense in depth: even if a session row were somehow left unrevoked, a disabled account cannot authenticate.
    with db.write_conn() as conn:
        conn.execute("UPDATE user_sessions SET revoked_at=NULL WHERE user_id=?", (alice["id"],))
    assert auth.get_session_user(t1) is None and auth.get_session_user(t2) is None

    # Re-disable (revoking those rows again), then re-enable: old tokens stay dead, a fresh login works.
    auth.update_user(admin, alice["id"], status="disabled")
    auth.update_user(admin, alice["id"], status="active")
    assert auth.get_session_user(t1) is None and auth.get_session_user(t2) is None
    user = auth.authenticate("alice", PWD)
    assert user["id"] == alice["id"] and user["status"] == "active"
    t3, _ = auth.create_session(alice["id"])
    assert auth.get_session_user(t3) is not None


def test_get_session_user_touches_last_seen_at_with_throttle(auth_env, monkeypatch):
    clock = _Clock()
    _freeze_auth_clock(monkeypatch, clock)
    admin = _make_user("root")
    assert auth.SESSION_TOUCH_SECONDS == 120
    token, session = auth.create_session(admin["id"])
    t0 = "2026-12-27T10:00:00+08:00"
    assert session["last_seen_at"] == t0

    def stored_last_seen() -> str:
        with db.read_conn() as conn:
            return conn.execute("SELECT last_seen_at FROM user_sessions WHERE id=?", (session["id"],)).fetchone()["last_seen_at"]

    clock.advance(seconds=30)
    info = auth.get_session_user(token)
    assert info is not None and info["session"]["last_seen_at"] == t0  # within throttle window: no write
    assert stored_last_seen() == t0

    clock.advance(seconds=200)  # 230s since last seen > 120s
    info = auth.get_session_user(token)
    touched = clock.iso_now()
    assert info is not None and info["session"]["last_seen_at"] == touched
    assert stored_last_seen() == touched

    clock.advance(seconds=10)  # immediately afterwards the touch is throttled again
    info = auth.get_session_user(token)
    assert info is not None and info["session"]["last_seen_at"] == touched
    assert stored_last_seen() == touched
    assert info["session"]["expires_at"] == "2027-01-26T10:00:00+08:00"  # touching never extends the TTL


# ===========================================================================
# 4. Password change + admin password reset
# ===========================================================================
def test_change_password_rejects_bad_current_and_revokes_other_sessions(auth_env):
    admin = _make_user("root")
    alice = _make_user("alice")
    t1, s1 = auth.create_session(alice["id"])
    t2, s2 = auth.create_session(alice["id"])
    t3, s3 = auth.create_session(alice["id"])

    with pytest.raises(auth.AuthForbiddenError) as excinfo:
        auth.change_password(alice["id"], "WrongCurrent#1", PWD2, keep_session_id=s2["id"])
    assert excinfo.value.status_code == 403
    assert auth.authenticate("alice", PWD)["id"] == alice["id"]  # password unchanged
    assert all(auth.get_session_user(t) is not None for t in (t1, t2, t3))  # sessions unchanged

    # Invalid new password is rejected before anything is revoked.
    with pytest.raises(auth.AuthValidationError):
        auth.change_password(alice["id"], PWD, "short", keep_session_id=s2["id"])
    assert all(auth.get_session_user(t) is not None for t in (t1, t2, t3))

    revoked = auth.change_password(alice["id"], PWD, PWD2, keep_session_id=s2["id"])
    assert revoked == 2
    assert auth.get_session_user(t1) is None and auth.get_session_user(t3) is None
    assert auth.get_session_user(t2) is not None  # the caller's own session survives
    with pytest.raises(auth.AuthUnauthorizedError):
        auth.authenticate("alice", PWD)
    assert auth.authenticate("alice", PWD2)["id"] == alice["id"]

    # Without keep_session_id every remaining session is revoked.
    assert auth.change_password(alice["id"], PWD2, PWD3) == 1
    assert auth.get_session_user(t2) is None
    with pytest.raises(auth.AuthUnauthorizedError):
        auth.authenticate("alice", PWD2)
    assert auth.authenticate("alice", PWD3)["id"] == alice["id"]

    with pytest.raises(auth.AuthNotFoundError) as excinfo:
        auth.change_password("usr_missing", PWD, PWD3)
    assert excinfo.value.status_code == 404

    # Other accounts' sessions are never touched.
    t_admin, _ = auth.create_session(admin["id"])
    assert auth.get_session_user(t_admin) is not None
    assert auth.authenticate("root", PWD)["id"] == admin["id"]


def test_admin_password_reset_revokes_target_sessions_and_self_patch_is_forbidden(auth_env):
    admin = _make_user("root")
    alice = _make_user("alice")
    t1, s1 = auth.create_session(alice["id"])
    t2, s2 = auth.create_session(alice["id"])
    t_admin, s_admin = auth.create_session(admin["id"])

    # Invalid reset password: rejected, target's password and sessions stay intact.
    with pytest.raises(auth.AuthValidationError):
        auth.update_user(admin, alice["id"], password="short")
    assert auth.get_session_user(t1) is not None and auth.get_session_user(t2) is not None
    assert auth.authenticate("alice", PWD)["id"] == alice["id"]

    updated = auth.update_user(admin, alice["id"], password=PWD2)
    assert updated["id"] == alice["id"]
    assert auth.get_session_user(t1) is None and auth.get_session_user(t2) is None  # all target sessions revoked
    with pytest.raises(auth.AuthUnauthorizedError):
        auth.authenticate("alice", PWD)
    assert auth.authenticate("alice", PWD2)["id"] == alice["id"]

    # An admin cannot reset their own password through update_user (the PATCH admin endpoint); self-service works.
    with pytest.raises(auth.AuthForbiddenError) as excinfo:
        auth.update_user(admin, admin["id"], password=PWD3)
    assert excinfo.value.status_code == 403
    assert auth.get_session_user(t_admin) is not None
    assert auth.authenticate("root", PWD)["id"] == admin["id"]

    assert auth.change_password(admin["id"], PWD, PWD3, keep_session_id=s_admin["id"]) == 0
    assert auth.get_session_user(t_admin) is not None
    assert auth.authenticate("root", PWD3)["id"] == admin["id"]
    with pytest.raises(auth.AuthUnauthorizedError):
        auth.authenticate("root", PWD)

    with pytest.raises(auth.AuthNotFoundError) as excinfo:
        auth.update_user(admin, "usr_missing", password=PWD2)
    assert excinfo.value.status_code == 404


# ===========================================================================
# 5. Admin lifecycle: list counts/search, update rules, last admin, cascade
# ===========================================================================
def test_list_users_counts_conversations_messages_and_active_sessions(auth_env):
    admin = _make_user("root", display_name="超级管理员")
    alice = _make_user("alice", display_name="运营 小王")
    bob = _make_user("bob")

    svc = QuantService()
    c1 = svc.create_ai_conversation("A1", user_id=alice["id"])["conversation"]["id"]
    c2 = svc.create_ai_conversation("A2", user_id=alice["id"])["conversation"]["id"]
    _insert_message(c1, "user", "问题1")
    _insert_message(c1, "assistant", "回答1")
    _insert_message(c2, "user", "问题2")
    b1 = svc.create_ai_conversation("B1", user_id=bob["id"])["conversation"]["id"]
    _insert_message(b1, "user", "B 的问题")

    # Alice: 2 active sessions, 1 of which is revoked -> 1 active. Bob: only an expired session -> 0 active.
    t_a1, _ = auth.create_session(alice["id"])
    t_a2, _ = auth.create_session(alice["id"])
    assert auth.revoke_session_by_token(t_a2) is True
    t_b, s_b = auth.create_session(bob["id"])
    with db.write_conn() as conn:
        conn.execute("UPDATE user_sessions SET expires_at=? WHERE id=?", ("2000-01-01T00:00:00+08:00", s_b["id"]))
    t_admin, _ = auth.create_session(admin["id"])

    users = auth.list_users()
    by_name = {u["username"]: u for u in users}
    assert [u["username"] for u in users][0] == "root"  # admins first
    assert {u["username"] for u in users} == {"root", "alice", "bob"}
    assert by_name["alice"]["conversation_count"] == 2
    assert by_name["alice"]["message_count"] == 3
    assert by_name["alice"]["active_sessions"] == 1
    assert by_name["bob"]["conversation_count"] == 1
    assert by_name["bob"]["message_count"] == 1
    assert by_name["bob"]["active_sessions"] == 0
    assert by_name["root"]["conversation_count"] == 0 and by_name["root"]["message_count"] == 0
    assert by_name["root"]["active_sessions"] == 1
    assert by_name["alice"]["display_name"] == "运营 小王" and by_name["root"]["display_name"] == "超级管理员"
    assert all("password_hash" not in u for u in users)

    # Search matches username or display name (ASCII case-insensitive), trims input, and returns all when empty.
    assert [u["username"] for u in auth.list_users("ali")] == ["alice"]
    assert [u["username"] for u in auth.list_users("ALI")] == ["alice"]
    assert [u["username"] for u in auth.list_users("运营")] == ["alice"]
    assert [u["username"] for u in auth.list_users("  alice  ")] == ["alice"]
    assert [u["username"] for u in auth.list_users("bob")] == ["bob"]
    assert auth.list_users("nobody") == []
    assert {u["username"] for u in auth.list_users("")} == {"root", "alice", "bob"}

    counts = auth.overview_counts()
    assert counts["conversations_total"] == 3 and counts["messages_total"] == 4
    assert counts["active_sessions"] == 2 and counts["users_total"] == 3


def test_update_user_fields_and_self_protection(auth_env):
    admin = _make_user("root")
    alice = _make_user("alice", display_name="Alice")

    updated = auth.update_user(admin, alice["id"], display_name="  运营   专员  ")
    assert updated["display_name"] == "运营 专员" and updated["role"] == "user" and updated["status"] == "active"

    assert auth.update_user(admin, alice["id"], role="admin")["role"] == "admin"
    assert auth.update_user(admin, alice["id"], role="user")["role"] == "user"  # second admin existed, demotion allowed
    assert auth.update_user(admin, alice["id"], status="disabled")["status"] == "disabled"
    assert auth.update_user(admin, alice["id"], status="active")["status"] == "active"

    for kwargs in ({"role": "owner"}, {"role": ""}, {"status": "locked"}):
        with pytest.raises(auth.AuthValidationError) as excinfo:
            auth.update_user(admin, alice["id"], **kwargs)
        assert excinfo.value.status_code == 400
    assert auth.get_user(alice["id"])["role"] == "user" and auth.get_user(alice["id"])["status"] == "active"

    with pytest.raises(auth.AuthNotFoundError) as excinfo:
        auth.update_user(admin, "usr_missing", display_name="x")
    assert excinfo.value.status_code == 404
    with pytest.raises(auth.AuthNotFoundError) as excinfo:
        auth.delete_user(admin, "usr_missing")
    assert excinfo.value.status_code == 404

    # Self-protection: the logged-in admin cannot demote, disable or delete themselves, nor reset their own password here.
    for kwargs in ({"role": "user"}, {"status": "disabled"}, {"password": PWD2}):
        with pytest.raises(auth.AuthForbiddenError) as excinfo:
            auth.update_user(admin, admin["id"], **kwargs)
        assert excinfo.value.status_code == 403
    with pytest.raises(auth.AuthForbiddenError) as excinfo:
        auth.delete_user(admin, admin["id"])
    assert excinfo.value.status_code == 403
    assert auth.get_user(admin["id"])["role"] == "admin" and auth.get_user(admin["id"])["status"] == "active"
    assert auth.authenticate("root", PWD)["id"] == admin["id"]

    # Editing one's own display name is still allowed.
    renamed = auth.update_user(admin, admin["id"], display_name="  Boss  ")
    assert renamed["display_name"] == "Boss" and renamed["role"] == "admin" and renamed["status"] == "active"


def test_last_active_admin_protections_and_disabled_admin_deletion(auth_env):
    admin = _make_user("root")
    second = _make_user("second")
    third = _make_user("third")

    # A second admin can be demoted while two active admins exist; self-demotion is still forbidden.
    assert auth.update_user(admin, second["id"], role="admin")["role"] == "admin"
    with pytest.raises(auth.AuthForbiddenError):
        auth.update_user(admin, admin["id"], role="user")
    assert auth.update_user(admin, second["id"], role="user")["role"] == "user"

    # Promote again, then disable: root is now the single active admin while `second` is still role=admin.
    assert auth.update_user(admin, second["id"], role="admin")["role"] == "admin"
    assert auth.update_user(admin, second["id"], status="disabled")["status"] == "disabled"
    assert auth.overview_counts()["admins"] == 1
    stale_admin_actor = auth.get_user(second["id"])
    assert stale_admin_actor["role"] == "admin" and stale_admin_actor["status"] == "disabled"

    # V3.7: root is the protected super administrator; nobody (stale admin, non-admin, or self)
    # may demote/disable/delete it. (The legacy last-active-admin guard stays as a safety net.)
    for kwargs in ({"role": "user"}, {"status": "disabled"}):
        with pytest.raises(auth.AuthForbiddenError) as excinfo:
            auth.update_user(stale_admin_actor, admin["id"], **kwargs)
        assert excinfo.value.status_code == 403 and "超级管理员" in str(excinfo.value)
    with pytest.raises(auth.AuthForbiddenError) as excinfo:
        auth.delete_user(stale_admin_actor, admin["id"])
    assert excinfo.value.status_code == 403 and "超级管理员" in str(excinfo.value)
    with pytest.raises(auth.AuthForbiddenError):
        auth.delete_user(third, admin["id"])  # non-admin service-level attempt
    for kwargs in ({"role": "user"}, {"status": "disabled"}):
        with pytest.raises(auth.AuthForbiddenError):
            auth.update_user(admin, admin["id"], **kwargs)
    with pytest.raises(auth.AuthForbiddenError):
        auth.delete_user(admin, admin["id"])
    assert auth.get_user(admin["id"])["role"] == "admin" and auth.get_user(admin["id"])["status"] == "active"
    assert auth.get_user(second["id"]) is not None

    # Regression: deleting a DISABLED admin is allowed while another active admin (root) remains.
    assert auth.delete_user(admin, second["id"]) == "second"
    assert auth.get_user(second["id"]) is None
    assert auth.overview_counts()["admins"] == 1
    assert auth.get_user(admin["id"]) is not None

    # An ACTIVE admin can still be deleted while another active admin exists; root remains the last one.
    assert auth.update_user(admin, third["id"], role="admin")["role"] == "admin"
    assert auth.overview_counts()["admins"] == 2
    assert auth.delete_user(admin, third["id"]) == "third"
    assert auth.overview_counts()["admins"] == 1
    assert auth.get_user(admin["id"]) is not None

    # Root is again the last active admin: deleting it is refused even for another account's actor dict.
    another = _make_user("another")
    with pytest.raises(auth.AuthForbiddenError) as excinfo:
        auth.delete_user(another, admin["id"])
    assert excinfo.value.status_code == 403 and "超级管理员" in str(excinfo.value)
    assert auth.get_user(admin["id"]) is not None


def test_delete_user_cascades_only_target_users_data(auth_env):
    admin = _make_user("root")
    alice = _make_user("alice")
    bob = _make_user("bob")

    svc = QuantService()
    a1 = svc.create_ai_conversation("Alice 1", user_id=alice["id"])["conversation"]["id"]
    a2 = svc.create_ai_conversation("Alice 2", user_id=alice["id"])["conversation"]["id"]
    b1 = svc.create_ai_conversation("Bob 1", user_id=bob["id"])["conversation"]["id"]
    _insert_message(a1, "assistant", "A briefing", kind="briefing")
    _insert_message(a1, "user", "A followup")
    _insert_message(a2, "user", "A2 followup")
    _insert_message(b1, "assistant", "B briefing", kind="briefing")

    auth.save_user_settings(alice["id"], {**DEFAULT_SETTINGS, "capital": 222222.0})
    auth.save_user_settings(bob["id"], {**DEFAULT_SETTINGS, "capital": 333333.0})
    t_a, s_a = auth.create_session(alice["id"])
    t_b, s_b = auth.create_session(bob["id"])
    t_admin, _ = auth.create_session(admin["id"])

    assert auth.delete_user(admin, alice["id"]) == "alice"

    assert auth.get_user(alice["id"]) is None
    assert auth.get_session_user(t_a) is None
    with pytest.raises(auth.AuthUnauthorizedError):
        auth.authenticate("alice", PWD)
    assert svc.list_ai_conversations(user_id=alice["id"]) == []

    with db.read_conn() as conn:
        def scalar(sql: str, params: tuple = ()) -> int:
            return int(conn.execute(sql, params).fetchone()[0])

        # Target's conversations, messages, sessions and settings are all gone.
        assert scalar("SELECT COUNT(*) FROM users WHERE id=?", (alice["id"],)) == 0
        assert scalar("SELECT COUNT(*) FROM ai_conversations WHERE user_id=?", (alice["id"],)) == 0
        assert scalar("SELECT COUNT(*) FROM ai_messages WHERE conversation_id IN (?,?)", (a1, a2)) == 0
        assert scalar("SELECT COUNT(*) FROM user_sessions WHERE user_id=?", (alice["id"],)) == 0
        assert scalar("SELECT COUNT(*) FROM user_settings WHERE user_id=?", (alice["id"],)) == 0
        # Other users' data is untouched.
        assert scalar("SELECT COUNT(*) FROM users WHERE id IN (?,?,?)", (admin["id"], bob["id"], alice["id"])) == 2
        assert scalar("SELECT COUNT(*) FROM ai_conversations WHERE user_id=?", (bob["id"],)) == 1
        assert scalar("SELECT COUNT(*) FROM ai_messages WHERE conversation_id=?", (b1,)) == 1
        assert scalar("SELECT COUNT(*) FROM user_sessions WHERE user_id=?", (bob["id"],)) == 1
        assert scalar("SELECT COUNT(*) FROM user_settings WHERE user_id=?", (bob["id"],)) == 1
        assert scalar("SELECT COUNT(*) FROM ai_conversations") == 1
        assert scalar("SELECT COUNT(*) FROM ai_messages") == 1

    assert auth.get_session_user(t_b) is not None
    assert auth.get_user_settings(bob["id"])["capital"] == 333333.0
    assert [c["id"] for c in svc.list_ai_conversations(user_id=bob["id"])] == [b1]
    assert auth.get_session_user(t_admin) is not None
    assert auth.get_user_settings(admin["id"]) == clean_settings(DEFAULT_SETTINGS)


# ===========================================================================
# 6. allow_registration persistence (+ admin events covered via the API below)
# ===========================================================================
def test_allow_registration_default_true_and_toggle_persists(auth_env):
    assert auth.allow_registration() is True
    assert auth.auth_status() == {
        "needs_setup": True, "has_users": False, "allow_registration": True, "user_count": 0,
        "max_users": 20, "max_sessions_per_user": 3, "registration_full": False,
    }
    with db.read_conn() as conn:
        assert int(conn.execute("SELECT COUNT(*) FROM system_settings").fetchone()[0]) == 0
    assert auth.get_system_setting("missing_key", "fallback") == "fallback"

    assert auth.set_allow_registration(False) is False
    assert auth.allow_registration() is False
    assert auth.get_system_setting("allow_registration") == "0"
    assert auth.auth_status()["allow_registration"] is False
    with db.read_conn() as conn:
        row = conn.execute("SELECT value, updated_at FROM system_settings WHERE key='allow_registration'").fetchone()
    assert row["value"] == "0" and row["updated_at"]

    assert auth.set_allow_registration(True) is True
    assert auth.allow_registration() is True
    assert auth.get_system_setting("allow_registration") == "1"
    assert auth.auth_status()["allow_registration"] is True


# ===========================================================================
# 7. AI conversations / briefings / settings isolation at the service layer
# ===========================================================================
def test_ai_conversations_are_scoped_to_their_owner(auth_env):
    _make_user("root")
    alice = _make_user("alice")
    bob = _make_user("bob")
    svc = QuantService()

    a_data = svc.create_ai_conversation("Alice 私有对话", user_id=alice["id"])
    a_id = a_data["conversation"]["id"]
    assert a_data["conversation"]["user_id"] == alice["id"]
    _insert_message(a_id, "user", "Alice 的问题")
    _insert_message(a_id, "assistant", "Alice 的回答")
    b_data = svc.create_ai_conversation("Bob 私有对话", user_id=bob["id"])
    b_id = b_data["conversation"]["id"]
    assert b_data["conversation"]["user_id"] == bob["id"]

    # Listings are scoped; the unscoped legacy call still lists everything for old tests/tools.
    assert [c["id"] for c in svc.list_ai_conversations(user_id=alice["id"])] == [a_id]
    assert [c["id"] for c in svc.list_ai_conversations(user_id=bob["id"])] == [b_id]
    assert {c["id"] for c in svc.list_ai_conversations()} == {a_id, b_id}

    # Bob cannot read, rename/pin, update, delete, resolve or chat inside Alice's conversation.
    with pytest.raises(KeyError):
        svc.get_ai_conversation(a_id, user_id=bob["id"])
    with pytest.raises(KeyError):
        svc.update_ai_conversation(a_id, title="hijacked", pinned=True, user_id=bob["id"])
    with pytest.raises(KeyError):
        svc.delete_ai_conversation(a_id, user_id=bob["id"])
    with pytest.raises(KeyError):
        svc._ensure_conversation(a_id, user_id=bob["id"])
    events = list(svc.stream_ai_chat("偷看 Alice 的对话", a_id, clean_settings(DEFAULT_SETTINGS), user_id=bob["id"]))
    assert len(events) == 1 and events[0]["type"] == "error" and "对话不存在" in events[0]["message"]

    # Alice's conversation is byte-for-byte untouched after all of Bob's attempts.
    with db.read_conn() as conn:
        row = conn.execute("SELECT * FROM ai_conversations WHERE id=?", (a_id,)).fetchone()
        messages = conn.execute("SELECT role, content FROM ai_messages WHERE conversation_id=? ORDER BY id ASC", (a_id,)).fetchall()
    assert row["user_id"] == alice["id"] and row["title"] == "Alice 私有对话" and row["pinned"] == 0
    assert [(m["role"], m["content"]) for m in messages] == [("user", "Alice 的问题"), ("assistant", "Alice 的回答")]
    assert [c["id"] for c in svc.list_ai_conversations(user_id=bob["id"])] == [b_id]  # no stray conversation was created for Bob

    # Alice keeps full control of her own conversation.
    renamed = svc.update_ai_conversation(a_id, title="Alice 新标题", pinned=True, user_id=alice["id"])
    assert renamed["conversation"]["title"] == "Alice 新标题" and renamed["conversation"]["pinned"] is True
    assert svc.get_ai_conversation(a_id, user_id=alice["id"])["messages"][0]["content"] == "Alice 的问题"
    assert [c["id"] for c in svc.list_ai_conversations(user_id=alice["id"])] == [a_id]

    deleted = svc.delete_ai_conversation(a_id, user_id=alice["id"])
    assert deleted["deleted"] == a_id and deleted["conversations"] == []
    assert _count("SELECT COUNT(*) FROM ai_conversations WHERE id=?", (a_id,)) == 0
    assert _count("SELECT COUNT(*) FROM ai_messages WHERE conversation_id=?", (a_id,)) == 0
    assert [c["id"] for c in svc.list_ai_conversations(user_id=bob["id"])] == [b_id]


def test_ai_latest_and_default_conversation_do_not_leak_global_or_other_users(auth_env):
    admin = _make_user("root")
    alice = _make_user("alice")
    bob = _make_user("bob")
    svc = QuantService()

    # A pre-V3.6 global briefing still sits on disk in ai_latest.json.
    global_record = _legacy_record("ai_global", "全局旧简报：仅旧版单用户模式 / 无 user_id 调用可见")
    auth_env.ai_cache.write_text(json.dumps(global_record, ensure_ascii=False), encoding="utf-8")

    alice_record = _legacy_record("ai_alice", "Alice 专属简报：只属于 Alice", created_at="2026-12-27T09:00:00+08:00")
    alice_conv_id = svc._create_conversation_from_report(alice_record, user_id=alice["id"])

    # Unscoped legacy reads still work off the file; per-user reads never fall back to it or to someone else's briefing.
    assert svc.get_ai_latest()["id"] == "ai_global"
    assert svc.get_ai_latest_for_user(None)["id"] == "ai_global"
    alice_latest = svc.get_ai_latest_for_user(alice["id"])
    assert alice_latest is not None and alice_latest["id"] == "ai_alice" and alice_latest["analysis"] == alice_record["analysis"]
    assert svc.get_ai_latest_for_user(bob["id"]) is None
    assert svc.get_ai_latest_for_user(admin["id"]) is None

    # Bob (no conversations yet) gets a brand-new empty conversation; nothing is copied from the global cache or Alice.
    before = _count("SELECT COUNT(*) FROM ai_conversations")
    bob_conv = svc._ensure_conversation(None, user_id=bob["id"])
    assert bob_conv["user_id"] == bob["id"] and bob_conv["id"] != alice_conv_id
    assert _count("SELECT COUNT(*) FROM ai_conversations") == before + 1
    bob_data = svc.get_ai_conversation(None, user_id=bob["id"])
    assert bob_data["conversation"]["id"] == bob_conv["id"]
    assert bob_data["messages"] == [] and bob_data["latest_report"] is None
    bob_list = svc.list_ai_conversations(user_id=bob["id"])
    assert [c["id"] for c in bob_list] == [bob_conv["id"]] and bob_list[0]["message_count"] == 0
    assert _count("SELECT COUNT(*) FROM ai_messages WHERE conversation_id=?", (bob_conv["id"],)) == 0

    # Alice's default conversation resolves to her own; her briefing is still her latest.
    assert svc.get_ai_conversation(None, user_id=alice["id"])["conversation"]["id"] == alice_conv_id
    assert svc.get_ai_latest_for_user(alice["id"])["id"] == "ai_alice"

    # Once Bob has his own briefing it is his latest, and Alice's is unaffected.
    bob_record = _legacy_record("ai_bob", "Bob 专属简报", created_at="2026-12-27T10:00:00+08:00")
    svc._create_conversation_from_report(bob_record, user_id=bob["id"])
    assert svc.get_ai_latest_for_user(bob["id"])["id"] == "ai_bob"
    assert svc.get_ai_latest_for_user(bob["id"])["analysis"] == "Bob 专属简报"
    assert svc.get_ai_latest_for_user(alice["id"])["id"] == "ai_alice"
    assert svc.get_ai_latest_for_user(admin["id"]) is None

    # Browsing/creating user conversations never rewrites the legacy global cache file.
    assert json.loads(auth_env.ai_cache.read_text(encoding="utf-8"))["analysis"] == global_record["analysis"]

    # Per-user settings are independent as well.
    auth.save_user_settings(alice["id"], {**DEFAULT_SETTINGS, "capital": 211111.0})
    auth.save_user_settings(bob["id"], {**DEFAULT_SETTINGS, "capital": 322222.0})
    assert auth.get_user_settings(alice["id"])["capital"] == 211111.0
    assert auth.get_user_settings(bob["id"])["capital"] == 322222.0
    assert auth.get_user_settings(admin["id"])["capital"] == DEFAULT_SETTINGS["capital"]


def test_legacy_unscoped_default_conversation_still_seeds_from_global_briefing(auth_env):
    record = _legacy_record("ai_legacy", "旧版全局简报：兼容单用户模式")
    auth_env.ai_cache.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    svc = QuantService()

    conv = svc._ensure_conversation(None)  # legacy caller: no user_id
    assert conv["user_id"] == "" and conv["id"].startswith("conv_")
    assert _count("SELECT COUNT(*) FROM ai_conversations") == 1

    data = svc.get_ai_conversation(None)
    assert data["conversation"]["id"] == conv["id"]
    assert len(data["messages"]) == 1
    assert data["messages"][0]["kind"] == "briefing" and data["messages"][0]["content"] == record["analysis"]
    assert data["latest_report"]["id"] == "ai_legacy"

    # A second unscoped call reuses the seeded conversation instead of duplicating the briefing.
    again = svc.get_ai_conversation(None)
    assert again["conversation"]["id"] == conv["id"] and len(again["messages"]) == 1
    assert _count("SELECT COUNT(*) FROM ai_conversations") == 1


# ===========================================================================
# 8. Schema v9: fresh DB + migration from schema v8
# ===========================================================================
def test_fresh_database_is_schema_v9_with_account_tables(auth_env):
    assert db.SCHEMA_VERSION >= 9
    with db.read_conn() as conn:
        tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert {"users", "user_sessions", "user_settings", "system_settings", "admin_events"} <= tables
        assert {"ai_conversations", "ai_messages"} <= tables

        conversation_columns = {r["name"]: dict(r) for r in conn.execute("PRAGMA table_info(ai_conversations)").fetchall()}
        assert {"user_id", "pinned"} <= set(conversation_columns)
        assert conversation_columns["user_id"]["notnull"] == 1 and conversation_columns["pinned"]["notnull"] == 1

        user_columns = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
        assert {"id", "username", "display_name", "password_hash", "role", "status", "created_at", "updated_at", "last_login_at", "created_by"} <= user_columns
        session_columns = {r["name"] for r in conn.execute("PRAGMA table_info(user_sessions)").fetchall()}
        assert {"id", "user_id", "token_hash", "created_at", "last_seen_at", "expires_at", "revoked_at", "ip", "user_agent"} <= session_columns
        settings_columns = {r["name"] for r in conn.execute("PRAGMA table_info(user_settings)").fetchall()}
        assert {"user_id", "settings_json", "updated_at"} <= settings_columns
        event_columns = {r["name"] for r in conn.execute("PRAGMA table_info(admin_events)").fetchall()}
        assert {"id", "actor_user_id", "actor_username", "action", "target_user_id", "target_username", "detail_json", "created_at"} <= event_columns

        indexes = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
        assert {"idx_users_username_lower", "idx_user_sessions_user", "idx_ai_conversations_user", "idx_admin_events_time"} <= indexes
        versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
        assert db.SCHEMA_VERSION in versions and db.SCHEMA_VERSION >= 10

    # init_db is idempotent.
    db.init_db()
    db.init_db()
    assert _count("SELECT COUNT(*) FROM schema_migrations WHERE version=?", (db.SCHEMA_VERSION,)) == 1
    stats = db.db_stats()
    assert stats["schema_version"] == db.SCHEMA_VERSION >= 9 and stats["engine"] == "SQLite"
    assert _count("SELECT COUNT(*) FROM users") == 0 and _count("SELECT COUNT(*) FROM ai_conversations") == 0

    # Legacy-style inserts without user_id/pinned still work (defaults '' and 0).
    with db.write_conn() as conn:
        conn.execute(
            "INSERT INTO ai_conversations(id,title,created_at,updated_at) VALUES ('conv_default','t','2026-12-27T00:00:00+08:00','2026-12-27T00:00:00+08:00')"
        )
        row = conn.execute("SELECT user_id, pinned FROM ai_conversations WHERE id='conv_default'").fetchone()
    assert row["user_id"] == "" and row["pinned"] == 0


V8_SCHEMA_SQL = """
CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);
INSERT INTO schema_migrations(version, applied_at) VALUES (8, '2026-12-20T10:00:00+08:00');
CREATE TABLE ai_conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '今日作战会议',
    model TEXT NOT NULL DEFAULT '',
    model_display TEXT NOT NULL DEFAULT '',
    base_report_id TEXT,
    market_fetched_at TEXT,
    pinned INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE ai_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES ai_conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK(role IN ('user','assistant')),
    content TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'followup',
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
INSERT INTO ai_conversations(id,title,model,model_display,base_report_id,market_fetched_at,pinned,created_at,updated_at)
VALUES ('conv_legacy','旧版对话','legacy-model','Legacy Model','ai_old','2026-12-20T09:00:00+08:00',1,'2026-12-20T09:00:00+08:00','2026-12-20T09:00:00+08:00');
INSERT INTO ai_messages(conversation_id,role,content,kind,meta_json,created_at)
VALUES ('conv_legacy','assistant','旧版简报','briefing','{}','2026-12-20T09:00:00+08:00');
INSERT INTO ai_messages(conversation_id,role,content,kind,meta_json,created_at)
VALUES ('conv_legacy','user','旧版追问','followup','{}','2026-12-20T09:01:00+08:00');
"""


def test_schema8_database_migrates_user_id_and_first_admin_claims_legacy_rows(auth_env, tmp_path, monkeypatch):
    legacy_db = tmp_path / "legacy_v8.db"
    raw = sqlite3.connect(str(legacy_db))
    try:
        raw.executescript(V8_SCHEMA_SQL)
        raw.commit()
        old_columns = {row[1] for row in raw.execute("PRAGMA table_info(ai_conversations)").fetchall()}
    finally:
        raw.close()
    assert "user_id" not in old_columns and "pinned" in old_columns  # a genuine schema-v8 table

    monkeypatch.setattr(db, "DB_PATH", legacy_db)
    db.init_db()

    with db.read_conn() as conn:
        columns = {r["name"] for r in conn.execute("PRAGMA table_info(ai_conversations)").fetchall()}
        assert {"user_id", "pinned"} <= columns
        legacy = conn.execute("SELECT * FROM ai_conversations WHERE id='conv_legacy'").fetchone()
        assert legacy["user_id"] == "" and legacy["title"] == "旧版对话" and legacy["pinned"] == 1
        messages = conn.execute("SELECT role, content FROM ai_messages WHERE conversation_id='conv_legacy' ORDER BY id ASC").fetchall()
        assert [(m["role"], m["content"]) for m in messages] == [("assistant", "旧版简报"), ("user", "旧版追问")]
        versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
    assert 8 in versions and db.SCHEMA_VERSION in versions
    assert auth.overview_counts()["unowned_conversations"] == 1

    # First admin after the migration claims the preserved legacy rows; data is kept and schema version recorded.
    admin, bootstrap = auth.register_user("migrator", PWD)
    assert bootstrap is True and admin["role"] == "admin"
    with db.read_conn() as conn:
        owner = conn.execute("SELECT user_id FROM ai_conversations WHERE id='conv_legacy'").fetchone()["user_id"]
        message_count = int(conn.execute("SELECT COUNT(*) FROM ai_messages WHERE conversation_id='conv_legacy'").fetchone()[0])
        versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
    assert owner == admin["id"] and message_count == 2
    assert 8 in versions and db.SCHEMA_VERSION in versions
    assert auth.overview_counts()["unowned_conversations"] == 0
    assert auth.get_user_settings(admin["id"]) == clean_settings(DEFAULT_SETTINGS)
    # The migrated conversation is visible to its new owner and readable as a briefing.
    svc = QuantService()
    assert [c["id"] for c in svc.list_ai_conversations(user_id=admin["id"])] == ["conv_legacy"]
    assert svc.get_ai_latest_for_user(admin["id"])["analysis"] == "旧版简报"
    # The unscoped legacy read path still comes from ai_latest.json (absent in this temp env), never from another user's rows.
    assert svc.get_ai_latest() is None and svc.get_ai_latest_for_user(None) is None


# ===========================================================================
# 9. API layer (FastAPI TestClient against a temp DB)
# ===========================================================================
def test_api_auth_status_bootstrap_register_login_logout_and_duplicate(api_env):
    client = api_env.client

    resp = client.get("/api/auth/status")
    assert resp.status_code == 200
    status = resp.json()
    assert status["needs_setup"] is True and status["has_users"] is False
    assert status["allow_registration"] is True and status["user_count"] == 0
    assert status["schema"] == db.SCHEMA_VERSION >= 9
    assert status["version"] == main_module.__version__

    # First registration bootstraps the admin and returns a usable session.
    resp = client.post("/api/auth/register", json={"username": "RootAdmin", "password": PWD, "display_name": "站长"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is True and data["setup"] is True
    admin, admin_token = data["user"], data["token"]
    assert admin["role"] == "admin" and admin["display_name"] == "站长"
    assert data["session"]["active"] is True and data["session"]["current"] is True
    assert client.get("/api/auth/status").json()["needs_setup"] is False

    # Second self-registration is a regular member.
    resp = client.post("/api/auth/register", json={"username": "alice", "password": PWD, "display_name": "Alice"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["setup"] is False and data["user"]["role"] == "user"
    alice, alice_token1 = data["user"], data["token"]
    sessions = client.get("/api/auth/sessions", headers=_bearer(alice_token1)).json()["sessions"]
    assert len(sessions) == 1 and sessions[0]["current"] is True

    # Duplicate usernames conflict regardless of case/whitespace.
    for duplicate in ("alice", "ALICE", "  Alice  "):
        resp = client.post("/api/auth/register", json={"username": duplicate, "password": PWD})
        assert resp.status_code == 409, (duplicate, resp.status_code, resp.text)
        assert "用户名" in resp.json()["detail"]

    # Wrong password / unknown user / empty credentials all fail with 401.
    for payload in (
        {"username": "alice", "password": "Wrong!Pass#36"},
        {"username": "nobody", "password": PWD},
        {"username": "", "password": ""},
    ):
        resp = client.post("/api/auth/login", json=payload)
        assert resp.status_code == 401, (payload, resp.status_code, resp.text)

    resp = client.post("/api/auth/login", json={"username": "alice", "password": PWD})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is True and data["user"]["id"] == alice["id"] and data["token"]
    alice_token2 = data["token"]
    assert alice_token2 != alice_token1

    me = client.get("/api/auth/me", headers=_bearer(alice_token2))
    assert me.status_code == 200
    me_data = me.json()
    assert me_data["user"]["id"] == alice["id"] and me_data["user"]["role"] == "user"
    assert me_data["session"]["current"] is True and me_data["session"]["active"] is True
    sessions = client.get("/api/auth/sessions", headers=_bearer(alice_token2)).json()["sessions"]
    assert len(sessions) == 2 and sum(1 for s in sessions if s["current"]) == 1

    # Protected endpoints require a valid session.
    for headers in ({}, _bearer("not-a-session")):
        resp = client.get("/api/ai/conversations", headers=headers)
        assert resp.status_code == 401 and resp.json()["code"] == "login_required"
    resp = client.get("/api/ai/conversations", headers=_bearer(alice_token2))
    assert resp.status_code == 200 and resp.json() == {"conversations": []}

    # Logout only revokes the presented session; the account's other session keeps working.
    resp = client.post("/api/auth/logout", headers=_bearer(alice_token2))
    assert resp.status_code == 200 and resp.json() == {"ok": True, "revoked": True}
    resp = client.get("/api/auth/me", headers=_bearer(alice_token2))
    assert resp.status_code == 401 and resp.json()["code"] == "login_required"
    assert client.get("/api/auth/me", headers=_bearer(alice_token1)).status_code == 200
    # Reusing the revoked token (or calling logout without one) is stopped by the session middleware.
    assert client.post("/api/auth/logout", headers=_bearer(alice_token2)).status_code == 401
    assert client.post("/api/auth/logout").status_code == 401
    assert client.get("/api/admin/users", headers=_bearer(alice_token1)).status_code == 403
    assert client.get("/api/admin/users", headers=_bearer(admin_token)).status_code == 200


def test_api_registration_toggle_disabled_login_and_admin_created_user(api_env):
    client = api_env.client
    admin, admin_token = _register_api(client, "root", display_name="Root")
    admin_headers = _bearer(admin_token)

    resp = client.get("/api/admin/settings", headers=admin_headers)
    assert resp.status_code == 200 and resp.json() == {
        "allow_registration": True,
        "max_users": 20,
        "max_sessions_per_user": 3,
        "user_count": 1,
        "can_edit": True,
    }

    resp = client.patch("/api/admin/settings", headers=admin_headers, json={"allow_registration": False})
    assert resp.status_code == 200 and resp.json()["allow_registration"] is False and resp.json()["can_edit"] is True
    assert auth.allow_registration() is False

    # Self-registration is blocked while the switch is off...
    resp = client.post("/api/auth/register", json={"username": "blocked", "password": PWD})
    assert resp.status_code == 403 and "自助注册" in resp.json()["detail"]
    assert auth.count_users() == 1

    # ...but admin-created accounts bypass it and can log in while it is still off.
    resp = client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={"username": "created", "password": PWD, "display_name": "管理员创建", "role": "user"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    created, created_token = data["user"], None
    assert data["ok"] is True and created["role"] == "user" and created["display_name"] == "管理员创建"
    assert {u["username"] for u in data["users"]} == {"root", "created"}
    assert "user.create" in [e["action"] for e in auth.list_admin_events()]

    logged_in, created_token = _login_api(client, "created", PWD)
    assert logged_in["id"] == created["id"]

    # Case-insensitive duplicate through the admin create endpoint -> 409.
    resp = client.post("/api/admin/users", headers=admin_headers, json={"username": "CREATED", "password": PWD})
    assert resp.status_code == 409

    # Disabling a user invalidates their existing session and blocks new logins with 403.
    resp = client.patch(f"/api/admin/users/{created['id']}", headers=admin_headers, json={"status": "disabled"})
    assert resp.status_code == 200 and resp.json()["user"]["status"] == "disabled"
    resp = client.get("/api/auth/me", headers=_bearer(created_token))
    assert resp.status_code == 401 and resp.json()["code"] == "login_required"
    resp = client.post("/api/auth/login", json={"username": "created", "password": PWD})
    assert resp.status_code == 403 and "停用" in resp.json()["detail"]

    # Re-enabling does not resurrect the old session; a fresh login works.
    resp = client.patch(f"/api/admin/users/{created['id']}", headers=admin_headers, json={"status": "active"})
    assert resp.status_code == 200 and resp.json()["user"]["status"] == "active"
    assert client.get("/api/auth/me", headers=_bearer(created_token)).status_code == 401
    _, created_token2 = _login_api(client, "created", PWD)
    assert client.get("/api/auth/me", headers=_bearer(created_token2)).status_code == 200

    # PATCH settings without a value is a 400; toggling back on re-enables self-registration.
    resp = client.patch("/api/admin/settings", headers=admin_headers, json={})
    assert resp.status_code == 400
    resp = client.patch("/api/admin/settings", headers=admin_headers, json={"allow_registration": True})
    assert resp.status_code == 200 and resp.json()["allow_registration"] is True
    resp = client.post("/api/auth/register", json={"username": "selfserve", "password": PWD})
    assert resp.status_code == 200 and resp.json()["user"]["role"] == "user"
    assert {u["username"] for u in auth.list_users()} == {"root", "created", "selfserve"}


def test_api_permission_matrix_and_admin_overview(api_env):
    client = api_env.client
    admin, admin_token = _register_api(client, "root", display_name="Root")
    alice, alice_token = _register_api(client, "alice", display_name="Alice")
    admin_headers, user_headers = _bearer(admin_token), _bearer(alice_token)

    # Give the overview some data to count: an owned conversation and a second Alice session.
    resp = client.post("/api/ai/conversations", headers=user_headers, json={"title": "Alice 的对话"})
    assert resp.status_code == 200, resp.text
    alice_conversation = resp.json()["conversation"]["id"]
    _, alice_token2 = _login_api(client, "alice", PWD)

    # Seed a review snapshot so GET /api/review is a pure DB read (no market data loading).
    snapshot = {
        "account_id": "sim_unit", "strategy_id": "s_unit", "trade_date": "2026-12-26",
        "generated_at": "2026-12-26T16:00:00+08:00", "status": "watch", "health_score": 90,
        "triggers": [], "recommendations": [],
    }
    with db.write_conn() as conn:
        conn.execute(
            "INSERT INTO review_snapshots(account_id,strategy_id,trade_date,generated_at,status,health_score,payload_json) VALUES (?,?,?,?,?,?,?)",
            ("sim_unit", "s_unit", "2026-12-26", "2026-12-26T16:00:00+08:00", "watch", 90, json.dumps(snapshot, ensure_ascii=False)),
        )

    forbidden_requests = [
        ("GET", "/api/admin/overview", None),
        ("GET", "/api/admin/users", None),
        ("POST", "/api/admin/users", {"username": "hacker", "password": PWD}),
        ("PATCH", f"/api/admin/users/{admin['id']}", {"status": "disabled"}),
        ("DELETE", f"/api/admin/users/{admin['id']}", None),
        ("GET", "/api/admin/settings", None),
        ("PATCH", "/api/admin/settings", {"allow_registration": False}),
        ("GET", "/api/admin/sessions", None),
        ("DELETE", "/api/admin/sessions/sess_whatever", None),
        ("GET", "/api/admin/events", None),
        ("GET", "/api/accounts", None),
        ("GET", "/api/orders/whatever", None),
        ("GET", "/api/conditional", None),
        ("GET", "/api/automation/status", None),
        ("GET", "/api/audit", None),
        ("GET", "/api/db/stats", None),
        ("POST", "/api/refresh", None),
        ("POST", "/api/llm/config", {"provider": "openai_compatible", "model": "evil-model", "base_url": ""}),
        ("POST", "/api/llm/test", None),
        ("POST", "/api/strategies/backtest", {"strategy_id": "whatever"}),
        ("POST", "/api/review/run", {}),
        ("POST", "/api/sim/accounts", {"strategy_id": "s1", "name": "x"}),
    ]
    for method, path, payload in forbidden_requests:
        kwargs = {"headers": user_headers}
        if payload is not None:
            kwargs["json"] = payload
        resp = client.request(method, path, **kwargs)
        assert resp.status_code == 403, (method, path, resp.status_code, resp.text[:200])
        assert "管理员" in resp.json()["detail"], (method, path, resp.text[:200])

    # None of the forbidden requests changed any state.
    assert auth.get_user(admin["id"])["status"] == "active" and auth.get_user(admin["id"])["role"] == "admin"
    assert auth.allow_registration() is True and auth.count_users() == 2
    assert auth.get_user_settings(alice["id"]) == clean_settings(DEFAULT_SETTINGS)

    # Allowed read/research endpoints for a regular member.
    for path in (
        "/api/strategies", "/api/sim", "/api/review", "/api/auth/me", "/api/auth/sessions",
        "/api/ai/conversations", "/api/ai/latest", "/api/llm",
    ):
        resp = client.get(path, headers=_bearer(alice_token2))
        assert resp.status_code == 200, (path, resp.status_code, resp.text[:200])

    assert [c["id"] for c in client.get("/api/ai/conversations", headers=_bearer(alice_token2)).json()["conversations"]] == [alice_conversation]
    review = client.get("/api/review", headers=user_headers).json()
    assert review["accounts"][0]["account_id"] == "sim_unit"
    own_sessions = client.get("/api/auth/sessions", headers=_bearer(alice_token2)).json()["sessions"]
    assert len(own_sessions) == 2 and sum(1 for s in own_sessions if s["current"]) == 1
    # 403 even though Alice's session is valid; admin paths are role-gated, not merely login-gated.
    assert client.get("/api/admin/overview", headers=user_headers).status_code == 403

    # Admin overview payload.
    resp = client.get("/api/admin/overview", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["version"] == main_module.__version__ and body["schema"] == db.SCHEMA_VERSION >= 9
    stats = body["stats"]
    assert stats["users_total"] == 2 and stats["users_active"] == 2 and stats["users_disabled"] == 0
    assert stats["admins"] == 1
    assert stats["active_sessions"] == 3  # admin's register session + Alice's register session + Alice's login session
    assert stats["conversations_total"] == 1 and stats["messages_total"] == 0 and stats["unowned_conversations"] == 0
    assert stats["allow_registration"] is True and stats["db_size_mb"] >= 0
    assert stats["public_url"] is None
    server = body["server"]
    assert server["version"] == main_module.__version__ and server["schema"] == db.SCHEMA_VERSION >= 9
    assert server["auth_required"] is False
    assert server["llm_model"] == "Stub Model" and server["llm_connected"] is False
    assert body["db"]["path"] == str(api_env.env.db_path) and body["db"]["size_bytes"] > 0
    assert body["db"]["counts"]["ai_conversations"] == 1 and body["db"]["counts"]["review_snapshots"] == 1
    assert [u["username"] for u in body["users"]] == ["root", "alice"]
    assert all("password_hash" not in u for u in body["users"])
    assert body["users"][1]["conversation_count"] == 1 and body["users"][0]["conversation_count"] == 0
    assert len(body["sessions"]) == 3 and sum(1 for s in body["sessions"] if s["current"]) == 1
    assert {s["username"] for s in body["sessions"]} == {"root", "alice"}
    assert body["events"] and body["events"][0]["action"] == "user.register"
    assert body["events"][0]["target_username"] == "alice"
    assert "password_hash" not in resp.text and PWD not in resp.text

    # Admin can read the DB-backed admin/audit/research endpoints as well.
    for path in (
        "/api/admin/users", "/api/admin/sessions", "/api/admin/events", "/api/admin/settings",
        "/api/db/stats", "/api/audit", "/api/strategies", "/api/sim", "/api/review",
    ):
        resp = client.get(path, headers=admin_headers)
        assert resp.status_code == 200, (path, resp.status_code, resp.text[:200])
    users_payload = client.get("/api/admin/users", headers=admin_headers).json()
    assert users_payload["total"] == 2 and [u["username"] for u in users_payload["users"]] == ["root", "alice"]
    assert "password_hash" not in json.dumps(users_payload)
    assert client.get("/api/audit", headers=admin_headers).json()["chain"]["ok"] is True
    assert client.get("/api/db/stats", headers=admin_headers).json()["schema_version"] == db.SCHEMA_VERSION


def test_api_ai_conversation_and_latest_isolation(api_env):
    client = api_env.client
    admin, admin_token = _register_api(client, "root", display_name="Root")
    alice, alice_token = _register_api(client, "alice", display_name="Alice")
    bob, bob_token = _register_api(client, "bob", display_name="Bob")
    admin_headers, alice_headers, bob_headers = _bearer(admin_token), _bearer(alice_token), _bearer(bob_token)

    # Legacy global cache + an unowned legacy conversation + Alice's own briefing.
    global_record = _legacy_record("ai_global_api", "全局旧简报：不应泄露给任何已登录用户")
    api_env.env.ai_cache.write_text(json.dumps(global_record, ensure_ascii=False), encoding="utf-8")
    svc = service_module.get_service()
    alice_briefing = svc._create_conversation_from_report(
        _legacy_record("ai_alice_api", "Alice 的专属简报", created_at="2026-12-27T09:00:00+08:00"),
        user_id=alice["id"],
    )
    _seed_conversation("conv_legacy_api", "", "旧版共享对话")
    _insert_message("conv_legacy_api", "assistant", "旧版共享简报", kind="briefing")

    # Unclaimed legacy rows are not listed for a regular user.
    resp = client.get("/api/ai/conversations", headers=alice_headers)
    assert resp.status_code == 200 and [c["id"] for c in resp.json()["conversations"]] == [alice_briefing]

    # Alice creates a conversation via the API; it is owned by her.
    resp = client.post("/api/ai/conversations", headers=alice_headers, json={"title": "Alice 的 API 对话"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    alice_conv = data["conversation"]["id"]
    assert data["ok"] is True and data["conversation"]["user_id"] == alice["id"]
    assert {c["id"] for c in data["conversations"]} == {alice_briefing, alice_conv}

    resp = client.post("/api/ai/conversations", headers=bob_headers, json={"title": "Bob 的 API 对话"})
    assert resp.status_code == 200, resp.text
    bob_conv = resp.json()["conversation"]["id"]
    assert resp.json()["conversation"]["user_id"] == bob["id"]
    assert [c["id"] for c in client.get("/api/ai/conversations", headers=bob_headers).json()["conversations"]] == [bob_conv]

    # Bob cannot see, read, rename, delete, or chat in Alice's conversations nor in the unowned legacy one.
    assert [c["id"] for c in client.get("/api/ai/conversations", headers=bob_headers).json()["conversations"]] == [bob_conv]
    for foreign_id in (alice_conv, alice_briefing, "conv_legacy_api"):
        resp = client.get("/api/ai/conversation", params={"conversation_id": foreign_id}, headers=bob_headers)
        assert resp.status_code == 404, (foreign_id, resp.status_code, resp.text)
    resp = client.patch(f"/api/ai/conversations/{alice_conv}", headers=bob_headers, json={"title": "被篡改"})
    assert resp.status_code == 404
    resp = client.delete(f"/api/ai/conversations/{alice_conv}", headers=bob_headers)
    assert resp.status_code == 404
    resp = client.delete(f"/api/ai/conversations/{alice_briefing}", headers=bob_headers)
    assert resp.status_code == 404

    # Cross-user chat is rejected as an SSE error before any LLM call or message write.
    resp = client.post("/api/ai/chat", headers=bob_headers, json={"question": "偷看 Alice 的对话", "conversation_id": alice_conv})
    assert resp.status_code == 200 and "text/event-stream" in resp.headers.get("content-type", "")
    assert '"type": "error"' in resp.text and "对话不存在" in resp.text

    # Alice's conversation survived every cross-user attempt untouched.
    resp = client.get("/api/ai/conversation", params={"conversation_id": alice_conv}, headers=alice_headers)
    assert resp.status_code == 200, resp.text
    a_data = resp.json()
    assert a_data["conversation"]["title"] == "Alice 的 API 对话" and a_data["conversation"]["user_id"] == alice["id"]
    assert a_data["messages"] == []
    assert _count("SELECT COUNT(*) FROM ai_messages WHERE conversation_id=?", (alice_conv,)) == 0
    with db.read_conn() as conn:
        row = conn.execute("SELECT user_id, title FROM ai_conversations WHERE id=?", (alice_conv,)).fetchone()
    assert row["user_id"] == alice["id"] and row["title"] == "Alice 的 API 对话"

    # Admin (no conversations yet, but the global cache is on disk) gets a fresh empty conversation, not the global briefing.
    resp = client.get("/api/ai/conversation", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    admin_data = resp.json()
    admin_conv = admin_data["conversation"]["id"]
    assert admin_data["conversation"]["user_id"] == admin["id"]
    assert admin_conv not in {alice_briefing, alice_conv, bob_conv, "conv_legacy_api"}
    assert admin_data["messages"] == [] and admin_data["latest_report"] is None
    assert _count("SELECT COUNT(*) FROM ai_messages WHERE conversation_id=?", (admin_conv,)) == 0
    assert [c["id"] for c in client.get("/api/ai/conversations", headers=admin_headers).json()["conversations"]] == [admin_conv]

    # Latest briefing: only the caller's own; Bob sees nothing even though a global cache and Alice's briefing exist.
    resp = client.get("/api/ai/latest", headers=alice_headers)
    assert resp.status_code == 200 and resp.json()["ai"]["id"] == "ai_alice_api"
    resp = client.get("/api/ai/latest", headers=bob_headers)
    assert resp.status_code == 200 and resp.json()["ai"] is None
    resp = client.get("/api/ai/latest", headers=admin_headers)
    assert resp.status_code == 200 and resp.json()["ai"] is None

    # Alice can delete her own conversation; Bob's and the legacy row are untouched.
    resp = client.delete(f"/api/ai/conversations/{alice_conv}", headers=alice_headers)
    assert resp.status_code == 200 and resp.json()["deleted"] == alice_conv
    assert [c["id"] for c in client.get("/api/ai/conversations", headers=bob_headers).json()["conversations"]] == [bob_conv]
    assert [c["id"] for c in client.get("/api/ai/conversations", headers=alice_headers).json()["conversations"]] == [alice_briefing]
    assert _count("SELECT COUNT(*) FROM ai_conversations WHERE id=?", (alice_conv,)) == 0
    assert _count("SELECT COUNT(*) FROM ai_conversations WHERE id='conv_legacy_api' AND user_id=''") == 1
    assert _count("SELECT COUNT(*) FROM ai_messages WHERE conversation_id='conv_legacy_api'") == 1


def test_api_strategy_settings_are_persisted_per_user(api_env, monkeypatch):
    client = api_env.client
    admin, admin_token = _register_api(client, "root", display_name="Root")
    alice, alice_token = _register_api(client, "alice", display_name="Alice")
    admin_headers, alice_headers = _bearer(admin_token), _bearer(alice_token)

    # POST /api/settings returns the market payload; replace only that heavy builder with an echo stub.
    seen: list[tuple[str | None, dict]] = []

    def fake_payload(http_request=None):
        settings, user = main_module._settings_for(http_request)
        seen.append((user["id"] if user else None, dict(settings)))
        return {"meta": {"fetched_at": "2026-12-27T12:00:00+08:00"}, "settings": dict(settings), "user_id": user["id"] if user else None}

    monkeypatch.setattr(main_module, "_payload", fake_payload)

    alice_payload = {"capital": 234567.0, "max_position_pct": 33.0, "max_positions": 6, "risk_per_trade_pct": 1.5, "reward_risk_ratio": 3.0, "min_score": 72.0}
    assert auth.get_user_settings(alice["id"]) == clean_settings(DEFAULT_SETTINGS)
    assert auth.get_user_settings(admin["id"]) == clean_settings(DEFAULT_SETTINGS)

    resp = client.post("/api/settings", headers=alice_headers, json=alice_payload)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["user_id"] == alice["id"] and body["settings"]["capital"] == 234567.0
    assert seen[-1][0] == alice["id"]
    assert auth.get_user_settings(alice["id"]) == clean_settings(alice_payload)
    assert auth.get_user_settings(admin["id"]) == clean_settings(DEFAULT_SETTINGS)  # Alice's save didn't touch the admin

    admin_payload = {**alice_payload, "capital": 345678.0, "max_positions": 3}
    resp = client.post("/api/settings", headers=admin_headers, json=admin_payload)
    assert resp.status_code == 200, resp.text
    assert resp.json()["user_id"] == admin["id"] and resp.json()["settings"]["capital"] == 345678.0
    assert auth.get_user_settings(admin["id"]) == clean_settings(admin_payload)
    assert auth.get_user_settings(alice["id"]) == clean_settings(alice_payload)

    # Reset only resets the caller.
    resp = client.post("/api/settings/reset", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    assert auth.get_user_settings(admin["id"]) == clean_settings(DEFAULT_SETTINGS)
    assert auth.get_user_settings(alice["id"]) == clean_settings(alice_payload)

    resp = client.post("/api/settings/reset", headers=alice_headers)
    assert resp.status_code == 200
    assert auth.get_user_settings(alice["id"]) == clean_settings(DEFAULT_SETTINGS)

    # Invalid settings are rejected by request validation before persistence.
    resp = client.post("/api/settings", headers=alice_headers, json={**alice_payload, "capital": 10})
    assert resp.status_code == 422
    assert auth.get_user_settings(alice["id"]) == clean_settings(DEFAULT_SETTINGS)

    # Settings endpoints require a session, and the payload builder always receives an authenticated user id.
    assert client.post("/api/settings", json=alice_payload).status_code == 401
    assert client.post("/api/settings/reset").status_code == 401
    assert seen and all(user_id is not None for user_id, _ in seen)


def test_api_admin_user_management_self_guards_and_last_admin(api_env):
    client = api_env.client
    root, root_token = _register_api(client, "root", display_name="Root")
    alice, alice_token = _register_api(client, "alice", display_name="Alice")
    root_headers, alice_headers = _bearer(root_token), _bearer(alice_token)

    # Listing + search.
    resp = client.get("/api/admin/users", headers=root_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 2 and [u["username"] for u in data["users"]] == ["root", "alice"]
    assert all("password_hash" not in u for u in data["users"])
    assert [u["username"] for u in client.get("/api/admin/users?q=ali", headers=root_headers).json()["users"]] == ["alice"]
    resp = client.get("/api/admin/users?q=zzz", headers=root_headers)
    assert resp.status_code == 200 and resp.json() == {"users": [], "total": 0}
    assert client.get("/api/admin/users", headers=alice_headers).status_code == 403

    # Create user; validate role/username/password; duplicate (case-insensitive) -> 409.
    resp = client.post(
        "/api/admin/users",
        headers=root_headers,
        json={"username": "carol", "password": PWD, "display_name": "Carol", "role": "user"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    carol = data["user"]
    assert carol["role"] == "user" and carol["display_name"] == "Carol"
    assert {u["username"] for u in data["users"]} == {"root", "alice", "carol"}
    assert client.post("/api/admin/users", headers=root_headers, json={"username": "CAROL", "password": PWD}).status_code == 409
    assert client.post("/api/admin/users", headers=root_headers, json={"username": "badrole", "password": PWD, "role": "owner"}).status_code == 400
    assert client.post("/api/admin/users", headers=root_headers, json={"username": "x", "password": PWD}).status_code == 400
    assert client.post("/api/admin/users", headers=root_headers, json={"username": "shortpwd", "password": "short"}).status_code == 400
    assert auth.count_users() == 3

    # Promoting/demoting takes effect on the user's existing session immediately (role is re-read per request).
    resp = client.patch(f"/api/admin/users/{alice['id']}", headers=root_headers, json={"role": "admin"})
    assert resp.status_code == 200 and resp.json()["user"]["role"] == "admin"
    assert client.get("/api/admin/overview", headers=alice_headers).status_code == 200
    resp = client.patch(f"/api/admin/users/{alice['id']}", headers=root_headers, json={"role": "user"})
    assert resp.status_code == 200 and resp.json()["user"]["role"] == "user"
    assert client.get("/api/admin/overview", headers=alice_headers).status_code == 403
    assert client.get("/api/auth/me", headers=alice_headers).json()["user"]["role"] == "user"

    # Update fields + validation + unknown IDs -> 404.
    resp = client.patch(f"/api/admin/users/{alice['id']}", headers=root_headers, json={"display_name": "  Alice   二号  "})
    assert resp.status_code == 200 and resp.json()["user"]["display_name"] == "Alice 二号"
    assert client.patch(f"/api/admin/users/{alice['id']}", headers=root_headers, json={"role": "owner"}).status_code == 400
    assert client.patch(f"/api/admin/users/{alice['id']}", headers=root_headers, json={"status": "locked"}).status_code == 400
    assert client.patch("/api/admin/users/usr_missing", headers=root_headers, json={"display_name": "x"}).status_code == 404
    assert client.delete("/api/admin/users/usr_missing", headers=root_headers).status_code == 404
    assert client.post("/api/admin/users/usr_missing/revoke-sessions", headers=root_headers).status_code == 404

    # Self-protection: an admin cannot demote/disable/delete themselves or reset their own password through PATCH.
    for payload in ({"role": "user"}, {"status": "disabled"}, {"password": PWD2}):
        resp = client.patch(f"/api/admin/users/{root['id']}", headers=root_headers, json=payload)
        assert resp.status_code == 403, (payload, resp.status_code, resp.text)
        assert resp.json()["detail"]
    resp = client.delete(f"/api/admin/users/{root['id']}", headers=root_headers)
    assert resp.status_code == 403
    assert auth.get_user(root["id"])["role"] == "admin" and auth.get_user(root["id"])["status"] == "active"
    assert auth.authenticate("root", PWD)["id"] == root["id"]
    assert client.get("/api/admin/overview", headers=root_headers).status_code == 200
    # Editing one's own display name is still allowed.
    resp = client.patch(f"/api/admin/users/{root['id']}", headers=root_headers, json={"display_name": "Root 站长"})
    assert resp.status_code == 200 and resp.json()["user"]["display_name"] == "Root 站长"

    # Regression: promote carol to admin, disable her, then delete the DISABLED admin while root stays active.
    assert client.patch(f"/api/admin/users/{carol['id']}", headers=root_headers, json={"role": "admin"}).json()["user"]["role"] == "admin"
    resp = client.patch(f"/api/admin/users/{carol['id']}", headers=root_headers, json={"status": "disabled"})
    assert resp.status_code == 200 and resp.json()["user"]["status"] == "disabled"
    assert auth.overview_counts()["admins"] == 1  # only root is an active admin
    resp = client.delete(f"/api/admin/users/{carol['id']}", headers=root_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is True and data["deleted"] == carol["id"] and data["username"] == "carol"
    assert auth.get_user(carol["id"]) is None
    assert auth.overview_counts()["admins"] == 1 and auth.get_user(root["id"]) is not None

    # Normal last-active-admin protection at the API boundary: root still cannot delete/demote/disable itself.
    assert client.delete(f"/api/admin/users/{root['id']}", headers=root_headers).status_code == 403
    assert client.patch(f"/api/admin/users/{root['id']}", headers=root_headers, json={"role": "user"}).status_code == 403
    assert client.patch(f"/api/admin/users/{root['id']}", headers=root_headers, json={"status": "disabled"}).status_code == 403

    resp = client.get("/api/admin/users", headers=root_headers)
    assert resp.json()["total"] == 2 and [u["username"] for u in resp.json()["users"]] == ["root", "alice"]
    actions = [e["action"] for e in auth.list_admin_events(50)]
    assert {"admin.bootstrap", "user.register", "user.create", "user.update", "user.delete"} <= set(actions)


def test_api_admin_sessions_and_password_reset_flow(api_env):
    client = api_env.client
    root, r1 = _register_api(client, "root", display_name="Root")
    alice, a1 = _register_api(client, "alice", display_name="Alice")
    root_headers = _bearer(r1)

    _, a2 = _login_api(client, "alice", PWD)
    _, r2 = _login_api(client, "root", PWD)
    r1_sid, r2_sid, a1_sid, a2_sid = _sid(r1), _sid(r2), _sid(a1), _sid(a2)
    assert len({r1_sid, r2_sid, a1_sid, a2_sid}) == 4

    # Admin session list: 4 active sessions, user metadata, and only the caller's session flagged current.
    resp = client.get("/api/admin/sessions", headers=root_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["total"] == 4 and len(data["sessions"]) == 4
    assert {s["id"] for s in data["sessions"]} == {r1_sid, r2_sid, a1_sid, a2_sid}
    assert {s["username"] for s in data["sessions"]} == {"root", "alice"}
    assert sum(1 for s in data["sessions"] if s["current"]) == 1
    assert next(s for s in data["sessions"] if s["current"])["id"] == r1_sid
    assert all(s["active"] is True for s in data["sessions"])
    assert {s["role"] for s in data["sessions"] if s["username"] == "alice"} == {"user"}

    # Own session list for Alice (using her second session): current flag follows the presented token.
    resp = client.get("/api/auth/sessions", headers=_bearer(a2))
    assert resp.status_code == 200
    own = resp.json()["sessions"]
    assert {s["id"] for s in own} == {a1_sid, a2_sid}
    assert [s["id"] for s in own if s["current"]] == [a2_sid]

    # Alice cannot revoke the admin's session through her own endpoint (404; the admin session survives).
    resp = client.delete(f"/api/auth/sessions/{r1_sid}", headers=_bearer(a2))
    assert resp.status_code == 404
    assert client.get("/api/auth/me", headers=root_headers).status_code == 200

    # Alice revokes her own first session; the presented one keeps working.
    resp = client.delete(f"/api/auth/sessions/{a1_sid}", headers=_bearer(a2))
    assert resp.status_code == 200, resp.text
    assert [s["id"] for s in resp.json()["sessions"]] == [a2_sid]
    assert client.get("/api/auth/me", headers=_bearer(a1)).status_code == 401

    # Admin revokes one of Alice's sessions by id; cannot revoke their own current session; unknown -> 404.
    resp = client.delete(f"/api/admin/sessions/{a2_sid}", headers=root_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True and all(s["id"] != a2_sid for s in resp.json()["sessions"])
    assert client.get("/api/auth/me", headers=_bearer(a2)).status_code == 401
    resp = client.delete(f"/api/admin/sessions/{r1_sid}", headers=root_headers)
    assert resp.status_code == 400 and "当前会话" in resp.json()["detail"]
    assert client.delete("/api/admin/sessions/sess_missing", headers=root_headers).status_code == 404
    assert client.get("/api/auth/me", headers=root_headers).status_code == 200

    # Admin "revoke all sessions" for Alice: every remaining session dies, count is returned, unknown target -> 404.
    _, a3 = _login_api(client, "alice", PWD)
    resp = client.post(f"/api/admin/users/{alice['id']}/revoke-sessions", headers=root_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True and resp.json()["revoked"] == 1
    assert client.get("/api/auth/me", headers=_bearer(a3)).status_code == 401
    assert client.post("/api/admin/users/usr_missing/revoke-sessions", headers=root_headers).status_code == 404

    # Admin password reset: all target sessions revoked, old password fails, new password works.
    _, a4 = _login_api(client, "alice", PWD)
    resp = client.patch(f"/api/admin/users/{alice['id']}", headers=root_headers, json={"password": PWD2})
    assert resp.status_code == 200, resp.text
    assert resp.json()["user"]["id"] == alice["id"]
    assert client.get("/api/auth/me", headers=_bearer(a4)).status_code == 401
    assert client.post("/api/auth/login", json={"username": "alice", "password": PWD}).status_code == 401
    _, a5 = _login_api(client, "alice", PWD2)

    # An invalid reset password is rejected without touching the current password or sessions.
    resp = client.patch(f"/api/admin/users/{alice['id']}", headers=root_headers, json={"password": "short"})
    assert resp.status_code == 400
    assert client.get("/api/auth/me", headers=_bearer(a5)).status_code == 200
    assert client.post("/api/auth/login", json={"username": "alice", "password": PWD2}).status_code == 200

    # Self-service change-password: current password required; the current session survives while other sessions are revoked.
    resp = client.patch(f"/api/admin/users/{root['id']}", headers=root_headers, json={"password": PWD2})
    assert resp.status_code == 403 and "修改自己的密码" in resp.json()["detail"]
    resp = client.post("/api/auth/change-password", headers=root_headers, json={"current_password": "Wrong!Pass#36", "new_password": PWD3})
    assert resp.status_code == 403
    assert client.get("/api/auth/me", headers=_bearer(r1)).status_code == 200
    assert client.get("/api/auth/me", headers=_bearer(r2)).status_code == 200

    resp = client.post("/api/auth/change-password", headers=root_headers, json={"current_password": PWD, "new_password": PWD3})
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True and resp.json()["revoked_other_sessions"] == 1
    assert client.get("/api/auth/me", headers=_bearer(r1)).status_code == 200  # current session kept
    assert client.get("/api/auth/me", headers=_bearer(r2)).status_code == 401  # the other admin session revoked
    assert client.post("/api/auth/login", json={"username": "root", "password": PWD}).status_code == 401
    _, r3 = _login_api(client, "root", PWD3)
    assert client.get("/api/auth/me", headers=_bearer(r3)).status_code == 200
    # Alice's new password still works and was not affected by root's change.
    assert client.post("/api/auth/login", json={"username": "alice", "password": PWD2}).status_code == 200

    # Session-revocation events were recorded for both the admin target and the admin-only revoke endpoints.
    actions = [e["action"] for e in auth.list_admin_events(50)]
    assert {"session.revoke", "user.revoke_sessions", "user.reset_password"} <= set(actions)


def test_api_admin_events_recorded_for_lifecycle(api_env):
    client = api_env.client
    root, root_token = _register_api(client, "root", display_name="Root")
    alice, alice_token = _register_api(client, "alice", display_name="Alice")
    root_headers = _bearer(root_token)

    # user.create
    resp = client.post("/api/admin/users", headers=root_headers, json={"username": "carol", "password": PWD, "display_name": "Carol", "role": "user"})
    assert resp.status_code == 200, resp.text
    carol = resp.json()["user"]
    # user.update
    resp = client.patch(f"/api/admin/users/{alice['id']}", headers=root_headers, json={"display_name": "Alice Two"})
    assert resp.status_code == 200, resp.text
    # user.reset_password
    resp = client.patch(f"/api/admin/users/{carol['id']}", headers=root_headers, json={"password": PWD2})
    assert resp.status_code == 200, resp.text

    # session.revoke: Alice logs in again, admin deletes that specific session.
    _, alice_token2 = _login_api(client, "alice", PWD)
    alice_session2 = _sid(alice_token2)
    resp = client.delete(f"/api/admin/sessions/{alice_session2}", headers=root_headers)
    assert resp.status_code == 200, resp.text
    # user.revoke_sessions: revokes Alice's remaining (register-time) session.
    resp = client.post(f"/api/admin/users/{alice['id']}/revoke-sessions", headers=root_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["revoked"] == 1
    assert client.get("/api/auth/me", headers=_bearer(alice_token)).status_code == 401

    # settings.update (off, a blocked registration that must NOT be audited as an event, then on again).
    assert client.patch("/api/admin/settings", headers=root_headers, json={"allow_registration": False}).status_code == 200
    assert client.post("/api/auth/register", json={"username": "blocked", "password": PWD}).status_code == 403
    assert client.patch("/api/admin/settings", headers=root_headers, json={"allow_registration": True}).status_code == 200
    # user.delete
    resp = client.delete(f"/api/admin/users/{carol['id']}", headers=root_headers)
    assert resp.status_code == 200, resp.text

    resp = client.get("/api/admin/events", headers=root_headers)
    assert resp.status_code == 200, resp.text
    events = resp.json()["events"]
    by_action: dict[str, list[dict]] = defaultdict(list)
    for event in events:
        by_action[event["action"]].append(event)

    expected_actions = {
        "admin.bootstrap", "user.register", "user.create", "user.update", "user.reset_password",
        "user.revoke_sessions", "session.revoke", "settings.update", "user.delete",
    }
    assert set(by_action) == expected_actions
    assert len(by_action["settings.update"]) == 2 and all(len(v) == 1 for k, v in by_action.items() if k != "settings.update")
    assert [e["id"] for e in events] == sorted((e["id"] for e in events), reverse=True)
    assert events[0]["action"] == "user.delete"  # newest first
    assert all(e["created_at"] and isinstance(e["detail"], dict) for e in events)

    boot = by_action["admin.bootstrap"][0]
    assert boot["actor_username"] == "root" and boot["target_username"] == "root" and boot["detail"] == {"claimed_legacy": True}

    reg = by_action["user.register"][0]
    assert reg["actor_username"] == "alice" and reg["target_username"] == "alice" and reg["detail"] == {"source": "self"}

    create = by_action["user.create"][0]
    assert create["actor_username"] == "root" and create["target_username"] == "carol" and create["detail"] == {"role": "user"}

    update = by_action["user.update"][0]
    assert update["actor_username"] == "root" and update["target_username"] == "alice" and update["detail"] == {"display_name": "Alice Two"}

    reset = by_action["user.reset_password"][0]
    assert reset["actor_username"] == "root" and reset["target_username"] == "carol"
    assert reset["detail"] == {"password_reset": True} and "password" not in reset["detail"]

    revoked = by_action["user.revoke_sessions"][0]
    assert revoked["actor_username"] == "root" and revoked["target_username"] == "alice" and revoked["detail"] == {"revoked": 1}

    session_event = by_action["session.revoke"][0]
    assert session_event["actor_username"] == "root" and session_event["target_username"] == ""
    assert session_event["detail"] == {"session_id": alice_session2}

    settings_events = by_action["settings.update"]  # newest first: True (re-enabled), then False (disabled)
    assert [e["detail"] for e in settings_events] == [{"allow_registration": True}, {"allow_registration": False}]
    assert all(e["actor_username"] == "root" for e in settings_events)

    deleted = by_action["user.delete"][0]
    assert deleted["actor_username"] == "root" and deleted["target_username"] == "carol" and deleted["detail"] == {}

    # No raw password or hash ever reaches the admin event feed.
    serialized = json.dumps(events, ensure_ascii=False)
    assert PWD not in serialized and PWD2 not in serialized and "password_hash" not in serialized

    # The API is backed by the same rows as auth.list_admin_events, and ?limit= returns the newest N.
    assert [e["action"] for e in auth.list_admin_events(50)] == [e["action"] for e in events]
    limited = client.get("/api/admin/events?limit=2", headers=root_headers)
    assert limited.status_code == 200
    assert [e["id"] for e in limited.json()["events"]] == [e["id"] for e in events[:2]]
    assert [e["action"] for e in limited.json()["events"]] == ["user.delete", "settings.update"]


def test_api_access_token_layer_with_sessions_and_legacy_headers(api_env, monkeypatch):
    client = api_env.client
    monkeypatch.setenv("QUANTDESK_ACCESS_TOKEN", "test-token")
    server = {"X-QuantDesk-Token": "test-token"}

    # With a server access token configured, even public auth endpoints require it.
    resp = client.get("/api/auth/status")
    assert resp.status_code == 401 and "访问口令" in resp.json()["detail"]
    assert client.get("/api/auth/status", headers=_bearer("wrong")).status_code == 401
    assert client.get("/api/auth/status", headers={"X-QuantDesk-Token": "wrong"}).status_code == 401

    # X-QuantDesk-Token is accepted, and the legacy "Authorization: Bearer <server token>" form still works.
    assert client.get("/api/auth/status", headers=server).status_code == 200
    assert client.get("/api/auth/status", headers=_bearer("test-token")).status_code == 200
    assert client.get("/api/auth/status", headers={**server, **_bearer("test-token")}).status_code == 200

    # CORS preflight must not require the token.
    preflight = client.options(
        "/api/auth/status",
        headers={"Origin": "http://localhost", "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "authorization,x-quantdesk-token"},
    )
    assert preflight.status_code == 200

    # Registration is public (server token only): both accounts get session tokens.
    resp = client.post("/api/auth/register", headers=server, json={"username": "root", "password": PWD})
    assert resp.status_code == 200, resp.text
    admin, admin_token = resp.json()["user"], resp.json()["token"]
    resp = client.post("/api/auth/register", headers=server, json={"username": "alice", "password": PWD})
    assert resp.status_code == 200, resp.text
    alice, alice_token = resp.json()["user"], resp.json()["token"]
    assert admin["role"] == "admin" and alice["role"] == "user"

    # Login can carry the server token in X-QuantDesk-Token while Authorization already holds a session token.
    resp = client.post(
        "/api/auth/login",
        headers={**server, **_bearer(alice_token)},
        json={"username": "alice", "password": PWD},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["user"]["id"] == alice["id"]

    # Protected API: both layers are required.
    both = {**server, **_bearer(admin_token)}
    assert client.get("/api/ai/conversations", headers=both).status_code == 200
    # Session alone (no server token) -> stopped at the access-token layer.
    resp = client.get("/api/ai/conversations", headers=_bearer(admin_token))
    assert resp.status_code == 401 and "访问口令" in resp.json()["detail"]
    # Server token alone -> passes the token layer, then rejected for missing session.
    resp = client.get("/api/ai/conversations", headers=server)
    assert resp.status_code == 401 and resp.json()["code"] == "login_required"
    # The legacy server token in Authorization is not treated as a user session on protected paths.
    resp = client.get("/api/ai/conversations", headers=_bearer("test-token"))
    assert resp.status_code == 401 and resp.json()["code"] == "login_required"
    # Authorization session token + wrong X token -> rejected at the access-token layer.
    resp = client.get("/api/ai/conversations", headers={"X-QuantDesk-Token": "wrong-token", **_bearer(admin_token)})
    assert resp.status_code == 401 and "访问口令" in resp.json()["detail"]
    # A valid session reaches role-gated admin paths under both layers.
    assert client.get("/api/admin/overview", headers=both).status_code == 200
    resp = client.get("/api/admin/overview", headers={**server, **_bearer(alice_token)})
    assert resp.status_code == 403 and "管理员" in resp.json()["detail"]

    # Logout works under both layers and the revoked session is no longer accepted.
    resp = client.post("/api/auth/logout", headers={**server, **_bearer(alice_token)})
    assert resp.status_code == 200 and resp.json()["revoked"] is True
    resp = client.get("/api/auth/me", headers={**server, **_bearer(alice_token)})
    assert resp.status_code == 401 and resp.json()["code"] == "login_required"


# ===========================================================================
# 10. V3.9.1 login brute-force hardening (per account + global per-IP budgets)
# ===========================================================================
def test_login_per_ip_global_throttle_caps_username_rotation(api_env, monkeypatch):
    """V3.9.1: 40 attempts from one address across rotating usernames are blocked for 5 minutes."""

    assert api_env.main.LOGIN_IP_LIMIT == 40 and api_env.main.LOGIN_WINDOW_SECONDS == 300
    calls = {"n": 0}

    def _fail(*_args, **_kwargs):
        calls["n"] += 1
        raise auth.AuthUnauthorizedError("用户名或密码错误。")

    # Skip 40 real PBKDF2 verifications; the endpoint logic under test is the throttle layer.
    monkeypatch.setattr(auth, "authenticate", _fail)
    client = api_env.client
    attacker = {"X-Forwarded-For": "203.0.113.77"}
    for i in range(api_env.main.LOGIN_IP_LIMIT):
        resp = client.post("/api/auth/login", headers=attacker, json={"username": f"rotate{i}", "password": "WrongPass#1"})
        assert resp.status_code == 401, resp.text
    assert calls["n"] == api_env.main.LOGIN_IP_LIMIT

    blocked = client.post("/api/auth/login", headers=attacker, json={"username": "another-name", "password": "WrongPass#1"})
    assert blocked.status_code == 429
    assert "该网络登录尝试次数过多" in blocked.json()["detail"]
    assert blocked.headers.get("retry-after") == "300"
    assert calls["n"] == api_env.main.LOGIN_IP_LIMIT  # rejected before password verification

    # Another client IP keeps its own budget and still reaches authentication.
    other = client.post("/api/auth/login", headers={"X-Forwarded-For": "203.0.113.78"}, json={"username": "another-name", "password": "WrongPass#1"})
    assert other.status_code == 401
    assert calls["n"] == api_env.main.LOGIN_IP_LIMIT + 1


def test_login_per_account_throttle_is_still_enforced_within_ip_budget(api_env, monkeypatch):
    monkeypatch.setattr(auth, "authenticate", lambda *_a, **_k: (_ for _ in ()).throw(auth.AuthUnauthorizedError("用户名或密码错误。")))
    client = api_env.client
    headers = {"X-Forwarded-For": "203.0.113.90"}
    for _ in range(10):
        assert client.post("/api/auth/login", headers=headers, json={"username": "Feng", "password": "WrongPass#1"}).status_code == 401
    blocked = client.post("/api/auth/login", headers=headers, json={"username": "feng", "password": "WrongPass#1"})
    assert blocked.status_code == 429
    assert "登录尝试次数过多" in blocked.json()["detail"]
    assert blocked.headers.get("retry-after") == "300"
    # The same username from a different IP is independent.
    assert client.post("/api/auth/login", headers={"X-Forwarded-For": "203.0.113.91"}, json={"username": "feng", "password": "WrongPass#1"}).status_code == 401


def test_security_headers_are_set_and_hsts_requires_https(api_env):
    client = api_env.client
    plain = client.get("/api/health", headers={"X-Forwarded-Proto": "http"})
    assert plain.status_code == 200
    assert plain.headers["x-content-type-options"] == "nosniff"
    assert plain.headers["x-frame-options"] == "DENY"
    assert plain.headers["referrer-policy"] == "no-referrer"
    assert "camera=()" in plain.headers["permissions-policy"]
    assert "strict-transport-security" not in plain.headers
    # Cloudflare/other TLS terminators forward X-Forwarded-Proto=https.
    secure = client.get("/api/health", headers={"X-Forwarded-Proto": "https"})
    assert secure.status_code == 200
    assert secure.headers["strict-transport-security"] == "max-age=31536000"


# ===========================================================================
# 11. V3.9.2+ Android in-app update manifest + public APK download
# ===========================================================================
def test_app_update_manifest_download_and_public_access(api_env, monkeypatch):
    client = api_env.client
    updates = api_env.data_dir / "updates"
    updates.mkdir(parents=True, exist_ok=True)

    # No manifest published yet: clients get a clean "no update" response.
    empty = client.get("/api/app/update?platform=android&version_code=41")
    assert empty.status_code == 200
    assert empty.json()["update_available"] is False and empty.json()["latest"] is None
    assert client.get("/api/app/download").status_code == 404

    apk = b"PK\x03\x04 fake quantdesk apk payload for updater contract tests"
    apk_path = updates / "QuantDesk-3.11.0.apk"
    apk_path.write_bytes(apk)
    digest = hashlib.sha256(apk).hexdigest()
    manifest = {
        "platform": "android",
        "version": "3.11.0",
        "versionCode": 48,
        "fileName": "QuantDesk-3.11.0.apk",
        "size": len(apk),
        "sha256": digest,
        "publishedAt": "2026-12-28T20:45:00+08:00",
        "notes": "自动更新测试",
    }
    (updates / "latest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    # Debug-signed clients (versionCode <= 44) cannot install a release-signed APK over the
    # top; the feed must return a migration hint instead of an APK Android would reject.
    old = client.get("/api/app/update?platform=android&version_code=44")
    assert old.status_code == 200
    data = old.json()
    assert data["update_available"] is False
    assert data["migration_required"] is True and data["reason"] == "signature_migration_required"
    assert "卸载" in data["message"]
    latest = data["latest"]
    assert latest["version"] == "3.11.0" and latest["versionCode"] == 48
    assert latest["sha256"] == digest and latest["size"] == len(apk)
    assert latest["downloadUrl"] == "/api/app/download?v=3.11.0"
    assert latest["notes"] == "自动更新测试"
    old43 = client.get("/api/app/update?platform=android&version_code=43")
    assert old43.status_code == 200 and old43.json()["migration_required"] is True
    # release-signed 3.10.0 (versionCode 47) can update in-app to 3.11.0; release 3.11.0 (48) is current.
    release_old = client.get("/api/app/update?platform=android&version_code=47")
    assert release_old.status_code == 200 and release_old.json()["update_available"] is True
    assert not release_old.json().get("migration_required")
    current = client.get("/api/app/update?platform=android&version_code=48")
    assert current.status_code == 200 and current.json()["update_available"] is False
    assert not current.json().get("migration_required")

    # Download is public, returns exact bytes + checksum headers, and rejects stale versions.
    download = client.get(latest["downloadUrl"])
    assert download.status_code == 200
    assert download.content == apk
    assert download.headers["content-type"].startswith("application/vnd.android.package-archive")
    assert download.headers["x-quantdesk-sha256"] == digest
    assert download.headers["x-quantdesk-size"] == str(len(apk))
    assert "no-store" in download.headers["cache-control"]
    assert client.get("/api/app/download?v=0.0.0").status_code == 404

    # Even when the optional shared access token is enabled, self-update stays reachable so a
    # broken/old client can download a fixed build; other API paths still require the token.
    monkeypatch.setenv("QUANTDESK_ACCESS_TOKEN", "update-test-token")
    assert client.get("/api/app/update?version_code=41").status_code == 200
    assert client.get(latest["downloadUrl"]).status_code == 200
    assert client.get("/api/health").status_code == 401

    # For release-signed clients (versionCode >= 45) normal in-app auto-update resumes.
    future = b"PK\x03\x04 future release-signed quantdesk apk payload"
    future_path = updates / "QuantDesk-3.11.0.apk"
    future_path.write_bytes(future)
    future_digest = hashlib.sha256(future).hexdigest()
    future_manifest = {
        "platform": "android",
        "version": "3.11.0",
        "versionCode": 48,
        "fileName": "QuantDesk-3.11.0.apk",
        "size": len(future),
        "sha256": future_digest,
        "publishedAt": "2026-12-30T10:00:00+08:00",
        "notes": "release auto-update test",
    }
    (updates / "latest.json").write_text(json.dumps(future_manifest, ensure_ascii=False), encoding="utf-8")
    signed_old = client.get("/api/app/update?platform=android&version_code=47")
    assert signed_old.status_code == 200
    signed_data = signed_old.json()
    assert signed_data["update_available"] is True and not signed_data.get("migration_required")
    assert signed_data["latest"]["versionCode"] == 48 and signed_data["latest"]["downloadUrl"] == "/api/app/download?v=3.11.0"
    signed_current = client.get("/api/app/update?platform=android&version_code=48")
    assert signed_current.status_code == 200 and signed_current.json()["update_available"] is False
    future_dl = client.get(signed_data["latest"]["downloadUrl"])
    assert future_dl.status_code == 200 and future_dl.content == future
    assert future_dl.headers["x-quantdesk-sha256"] == future_digest


# ===========================================================================
# 12. V3.9.2 TOTP two-factor authentication (schema 13)
# ===========================================================================
def test_totp_rfc6238_vector_recovery_format_and_schema_tables(tmp_path, monkeypatch):
    # RFC 6238 SHA-1 test secret (ASCII "12345678901234567890").
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert auth.totp_code(secret, at_time=59) == "287082"
    assert auth.totp_code(secret, at_time=1111111109) == "081804"
    assert auth._totp_counter_for_code(secret, "287082", at_time=59) == 1
    assert auth._totp_counter_for_code(secret, "000000", at_time=59) is None
    codes = auth._generate_recovery_codes()
    assert len(codes) == 8 and len(set(codes)) == 8
    assert all(len(c) == 14 and len(c.split("-")) == 3 for c in codes)
    assert auth._hash_recovery_code(codes[0].lower().replace("-", " ")) == auth._hash_recovery_code(codes[0])
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "totp_schema.db")
    db.init_db()
    assert db.SCHEMA_VERSION >= 13 and db.db_stats()["schema_version"] == db.SCHEMA_VERSION
    with db.read_conn() as conn:
        tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert {"user_totp", "login_challenges"} <= tables


def test_totp_enrollment_login_recovery_and_disable(api_env, monkeypatch):
    client = api_env.client
    clock = {"now": 1_800_000_000.0}
    monkeypatch.setattr(auth, "_totp_now", lambda: clock["now"])
    # Register with a stable device_id so this owner session is not treated as a legacy login.
    reg = client.post("/api/auth/register", json={"username": "totpuser", "password": PWD, "display_name": "TOTP User", "device_id": "totp-owner"})
    assert reg.status_code == 200, reg.text
    member, token = reg.json()["user"], reg.json()["token"]
    H = _bearer(token)

    # Setup requires the current password and only creates a pending secret + QR.
    wrong_pw = client.post("/api/auth/totp/setup", headers=H, json={"password": "WrongPass#1"})
    assert wrong_pw.status_code == 403
    setup = client.post("/api/auth/totp/setup", headers=H, json={"password": PWD})
    assert setup.status_code == 200, setup.text
    data = setup.json()
    secret = data["secret"]
    assert len(secret) == 32
    assert data["otpauth_uri"].startswith("otpauth://totp/QuantDesk%3Atotpuser?secret=")
    assert "<svg" in data["qr_svg"] and "segno" in data["qr_svg"]
    pending = client.get("/api/auth/totp/status", headers=H).json()
    assert pending["enabled"] is False and pending["pending"] is True
    # Still password-only while merely pending.
    assert client.get("/api/auth/me", headers=H).json()["totp_enabled"] is False

    # Confirmation needs a valid current TOTP; recovery codes are returned once.
    assert client.post("/api/auth/totp/enable", headers=H, json={"code": "000000"}).status_code == 401
    enroll_code = auth.totp_code(secret)
    enabled = client.post("/api/auth/totp/enable", headers=H, json={"code": enroll_code})
    assert enabled.status_code == 200, enabled.text
    recovery = enabled.json()["recovery_codes"]
    assert enabled.json()["enabled"] is True and len(recovery) == 8 and len(set(recovery)) == 8
    assert client.get("/api/auth/me", headers=H).json()["totp_enabled"] is True
    st = client.get("/api/auth/totp/status", headers=H).json()
    assert st["enabled"] is True and st["recovery_codes_remaining"] == 8

    # Password step no longer returns a session; it returns a short-lived challenge instead.
    first = client.post("/api/auth/login", json={"username": "totpuser", "password": PWD, "device_id": "totp-dev-1"})
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert first_body["requires_totp"] is True and not first_body.get("token")
    challenge = first_body["challenge"]
    assert first_body["expires_in"] == 300 and len(challenge) >= 32
    bad = client.post("/api/auth/login/2fa", json={"challenge": challenge, "code": "000000", "device_id": "totp-dev-1"})
    assert bad.status_code == 401
    # The enrollment step already consumed the current TOTP counter; wait one period, then log in.
    clock["now"] += 30
    code2 = auth.totp_code(secret)
    ok2fa = client.post("/api/auth/login/2fa", json={"challenge": challenge, "code": code2, "device_id": "totp-dev-1"})
    assert ok2fa.status_code == 200, ok2fa.text
    tok2 = ok2fa.json()["token"]
    assert tok2 and client.get("/api/auth/me", headers=_bearer(tok2)).status_code == 200

    # Reusing the same TOTP code is rejected (replay protection).
    ch_replay = client.post("/api/auth/login", json={"username": "totpuser", "password": PWD, "device_id": "totp-dev-1"}).json()["challenge"]
    replay = client.post("/api/auth/login/2fa", json={"challenge": ch_replay, "code": code2, "device_id": "totp-dev-1"})
    assert replay.status_code == 401
    # A one-time recovery code works once and is then consumed.
    ch_rec = client.post("/api/auth/login", json={"username": "totpuser", "password": PWD, "device_id": "totp-dev-1"}).json()["challenge"]
    rec_ok = client.post("/api/auth/login/2fa", json={"challenge": ch_rec, "code": recovery[0].lower().replace("-", " "), "device_id": "totp-dev-1"})
    assert rec_ok.status_code == 200, rec_ok.text
    ch_rec2 = client.post("/api/auth/login", json={"username": "totpuser", "password": PWD, "device_id": "totp-dev-1"}).json()["challenge"]
    rec_reuse = client.post("/api/auth/login/2fa", json={"challenge": ch_rec2, "code": recovery[0], "device_id": "totp-dev-1"})
    assert rec_reuse.status_code == 401
    assert client.get("/api/auth/totp/status", headers=H).json()["recovery_codes_remaining"] == 7

    # Disable requires password + a fresh TOTP/recovery code and restores password-only login.
    clock["now"] += 30
    disable = client.post("/api/auth/totp/disable", headers=H, json={"password": PWD, "code": auth.totp_code(secret)})
    assert disable.status_code == 200, disable.text
    assert disable.json()["enabled"] is False
    after = client.post("/api/auth/login", json={"username": "totpuser", "password": PWD, "device_id": "totp-dev-1"})
    assert after.status_code == 200 and after.json().get("token") and "requires_totp" not in after.json()
    assert client.get("/api/auth/me", headers=H).json()["totp_enabled"] is False

    actions = [e["action"] for e in auth.list_admin_events(120)]
    assert {"auth.totp_enable", "auth.totp_disable", "auth.login_2fa", "auth.login_2fa_failed"} <= set(actions)


def test_admin_can_reset_member_totp_and_revoke_sessions(api_env, monkeypatch):
    client = api_env.client
    clock = {"now": 1_800_000_000.0}
    monkeypatch.setattr(auth, "_totp_now", lambda: clock["now"])
    root, root_token = _register_api(client, "root", display_name="Root")
    alice, alice_token = _register_api(client, "alice", display_name="Alice")
    H_alice = _bearer(alice_token)
    setup = client.post("/api/auth/totp/setup", headers=H_alice, json={"password": PWD}).json()
    enable = client.post("/api/auth/totp/enable", headers=H_alice, json={"code": auth.totp_code(setup["secret"])})
    assert enable.status_code == 200
    assert client.get("/api/auth/me", headers=H_alice).json()["totp_enabled"] is True

    # Member cannot call admin reset; superadmin can.
    assert client.post(f"/api/admin/users/{root['id']}/reset-totp", headers=H_alice).status_code == 403
    reset = client.post(f"/api/admin/users/{alice['id']}/reset-totp", headers=_bearer(root_token))
    assert reset.status_code == 200, reset.text
    assert reset.json()["reset"] is True and reset.json()["revoked_sessions"] >= 1
    assert client.get("/api/auth/me", headers=H_alice).status_code == 401
    fresh = client.post("/api/auth/login", json={"username": "alice", "password": PWD, "device_id": "alice-after-reset"})
    assert fresh.status_code == 200 and fresh.json().get("token"), fresh.text
    assert client.get("/api/auth/me", headers=_bearer(fresh.json()["token"])).json()["totp_enabled"] is False
    assert "user.reset_totp" in [e["action"] for e in auth.list_admin_events(50)]
