"""V3.10 open API bridge tests.

Most bridge tests use a local FakeQmtClient for deterministic success paths. The
real-adapter failure tests use the real ``QmtClient`` against an empty temporary
``userdata_mini`` directory (no terminal is available here), and assert fail-closed.
No network, real broker order, real xtquant terminal or production database is used.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from quantdesk import accounts as acct
from quantdesk import auth, broker_service, config as config_module, db, main as main_module, open_bridge, service as service_module
from quantdesk.broker_qmt import QmtClient, QmtError

PWD_ADMIN = "Bridge!Admin#2026"
PWD_USER = "Bridge!User#2026"
PWD_USER2 = "Bridge!Second#2026"


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------
def _noop_worker(stop_event) -> None:  # noqa: ARG001
    return None


def _fake_state() -> dict:
    return {
        "asset": {
            "account_id": "12345678",
            "cash": 100000.0,
            "available_cash": 100000.0,
            "frozen_cash": 0.0,
            "market_value": 0.0,
            "total_asset": 100000.0,
        },
        "positions": [],
        "orders": [],
        "trades": [],
        "submitted": [],
        "cancels": [],
        "next_order_id": 9001,
        "connect_attempts": 0,
    }


class FakeQmtClient:
    state: dict = {}

    def __init__(self, cfg, timeout=8.0):  # noqa: ARG002
        self.cfg = cfg

    def connect(self):
        st = self.state
        st["connect_attempts"] = int(st.get("connect_attempts") or 0) + 1
        if st.get("fail_connect"):
            raise QmtError(st.get("fail_message") or "QMT 终端连接失败（返回码 -1）")

    def close(self):
        pass

    def query_asset(self):
        return dict(self.state["asset"])

    def query_positions(self):
        return [dict(x) for x in self.state["positions"]]

    def query_orders(self):
        return [dict(x) for x in self.state["orders"]]

    def query_trades(self):
        return [dict(x) for x in self.state["trades"]]

    def submit_order(self, *, symbol, side, shares, price, remark, order_type="LIMIT"):
        st = self.state
        if st.get("fail_submit"):
            raise QmtError(st["fail_submit"])
        st["submitted"].append({"symbol": symbol, "side": side, "shares": shares, "price": price, "remark": remark, "order_type": order_type})
        oid = int(st.get("next_order_id") or 9001)
        st["next_order_id"] = oid + 1
        otype = 23 if side == "buy" else 24
        st["orders"].append(
            {
                "account_id": "12345678",
                "stock_code": "000088.SZ" if symbol == "sz000088" else symbol,
                "order_id": oid,
                "order_sysid": f"SYS{oid}",
                "order_time": time.time(),
                "order_type": otype,
                "order_volume": shares,
                "price_type": 11,
                "price": price,
                "traded_volume": 0,
                "traded_price": 0,
                "order_status": 50,
                "status_msg": "已报",
                "strategy_name": "QuantDesk",
                "order_remark": remark,
                "offset_flag": 0,
                "instrument_name": "测试股份",
            }
        )
        return oid

    def cancel_order(self, broker_order_id):
        st = self.state
        st["cancels"].append(str(broker_order_id))
        if st.get("fail_cancel"):
            raise QmtError(st["fail_cancel"])
        for order in st["orders"]:
            if str(order["order_id"]) == str(broker_order_id):
                order["order_status"] = 54
                order["status_msg"] = "已撤"
                return 0
        return -1


def _install_fake(monkeypatch, state: dict | None = None) -> dict:
    st = state if state is not None else _fake_state()
    FakeQmtClient.state = st
    monkeypatch.setattr(broker_service, "QmtClient", FakeQmtClient)
    return st


def _enable_external(monkeypatch, *, open_api: bool = True, trading: bool = True) -> None:
    monkeypatch.setenv("QUANTDESK_OPEN_BRIDGE", "1" if open_api else "0")
    monkeypatch.setenv("QUANTDESK_BRIDGE_TRADING", "1" if trading else "0")
    open_bridge.reset_rate_limits()


@pytest.fixture()
def bridge_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "quant_data"
    data_dir.mkdir()
    history_dir = data_dir / "history"
    history_dir.mkdir()
    db_path = data_dir / "quantdesk.db"
    monkeypatch.setenv("QUANTDESK_DATA_DIR", str(data_dir))
    for name in (
        "QUANTDESK_OPEN_BRIDGE",
        "QUANTDESK_BRIDGE_TRADING",
        "QUANTDESK_BRIDGE_TRUST_PROXY",
        "QUANTDESK_BRIDGE_KEY_DAYS",
        "QUANTDESK_BRIDGE_MAX_ORDER_AMOUNT",
        "QUANTDESK_BRIDGE_MAX_DAILY_ORDERS",
        "QUANTDESK_BRIDGE_MAX_DAILY_AMOUNT",
        "QUANTDESK_BRIDGE_MAX_POSITION_PCT",
        "QUANTDESK_BRIDGE_RPM",
        "QUANTDESK_BRIDGE_TRADE_RPM",
        "QUANTDESK_BRIDGE_SYNC_RPM",
        "QUANTDESK_ACCESS_TOKEN",
    ):
        monkeypatch.delenv(name, raising=False)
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
    monkeypatch.setattr(service_module, "_SERVICE", None)
    monkeypatch.setattr(main_module, "DATA_DIR", data_dir)
    monkeypatch.setattr(main_module, "_bg_worker", _noop_worker)
    monkeypatch.setattr(main_module, "_automation_worker", _noop_worker)
    monkeypatch.setattr(main_module, "_sim_review_worker", _noop_worker)

    def _forbidden_refresh(self, *, force: bool = False):  # noqa: ARG001
        raise AssertionError("QuantService.refresh must not be called by open-bridge tests")

    monkeypatch.setattr(service_module.QuantService, "refresh", _forbidden_refresh)
    main_module._AUTH_THROTTLE.clear()
    open_bridge.reset_rate_limits()
    db.init_db()
    with TestClient(main_module.app) as client:
        yield SimpleNamespace(client=client, tmp_path=tmp_path, data_dir=data_dir, db_path=db_path)
    main_module._AUTH_THROTTLE.clear()
    open_bridge.reset_rate_limits()


def _register_admin(client: TestClient) -> dict:
    resp = client.post(
        "/api/auth/register",
        json={"username": "bridge_admin", "password": PWD_ADMIN, "display_name": "Bridge Admin", "device_id": "dev-admin"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _create_user(admin_user: dict, username: str, password: str) -> dict:
    user, _ = auth.register_user(username, password, created_by=admin_user["id"])
    token, _session = auth.create_session(user["id"], user_agent="pytest", ip="127.0.0.1", device_id="dev-" + username)
    return {"user": user, "token": token}


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _api_key(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def _create_key(client: TestClient, headers: dict, *, label: str = "test-key", scopes: list[str] | None = None, expires_in_days: int | None = None, allowed_ips: list[str] | None = None) -> dict:
    body: dict = {"label": label, "scopes": scopes if scopes is not None else ["read"], "allowed_ips": allowed_ips or []}
    if expires_in_days is not None:
        body["expires_in_days"] = expires_in_days
    resp = client.post("/api/bridge/keys", headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _ack_and_enable(client: TestClient, headers: dict) -> None:
    ack = client.post(
        "/api/bridge/trading/ack",
        headers=headers,
        json={"ack_version": open_bridge.RISK_ACK_VERSION, "confirm": True},
    )
    assert ack.status_code == 200, ack.text
    enable = client.post("/api/bridge/trading/enable", headers=headers)
    assert enable.status_code == 200, enable.text


def _assert_error(resp, status: int, code: str) -> dict:
    assert resp.status_code == status, f"expected {status}/{code}, got {resp.status_code}: {resp.text}"
    body = resp.json()
    assert body.get("ok") is False, body
    assert body["error"]["code"] == code, body
    return body


def _order_body(account_id: str, *, client_order_id: str = "cid-1", symbol: str = "sz000088", side: str = "buy", shares: int = 100, price: float = 5.0, dry_run: bool = False, reason: str = "unit test") -> dict:
    return {
        "client_order_id": client_order_id,
        "account_id": account_id,
        "symbol": symbol,
        "side": side,
        "shares": shares,
        "price": price,
        "order_type": "LIMIT",
        "reason": reason,
        "dry_run": dry_run,
    }


@pytest.fixture()
def trading(bridge_env, monkeypatch):
    client = bridge_env.client
    admin = _register_admin(client)
    admin_headers = _bearer(admin["token"])
    user = _create_user(admin["user"], "bridge_user", PWD_USER)
    user_headers = _bearer(user["token"])
    _enable_external(monkeypatch)
    state = _install_fake(monkeypatch)
    qmt_dir = bridge_env.tmp_path / "userdata_mini"
    qmt_dir.mkdir()
    account = acct.create_account(
        {
            "name": "QMT Bridge Test",
            "account_type": "qmt_real",
            "broker": "测试券商",
            "account_no": "12345678",
            "qmt_path": str(qmt_dir),
            "qmt_account_type": "STOCK",
        }
    )
    aid = account["id"]
    bind = client.patch(
        f"/api/admin/bridge/accounts/{aid}",
        headers=admin_headers,
        json={"user_id": user["user"]["id"]},
    )
    assert bind.status_code == 200, bind.text
    broker_service.sync_qmt_account(aid)
    trade_key = _create_key(client, user_headers, label="trade-key", scopes=["read", "trade"])
    _ack_and_enable(client, user_headers)
    return SimpleNamespace(
        client=client,
        env=bridge_env,
        admin=admin,
        admin_headers=admin_headers,
        user=user,
        user_headers=user_headers,
        account_id=aid,
        qmt_dir=qmt_dir,
        trade_key=trade_key,
        trade_headers=_bearer(trade_key["api_key"]),
        fake_state=state,
    )


def _orders_count() -> int:
    with db.read_conn() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0])


def _idem_count() -> int:
    with db.read_conn() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM bridge_idempotency").fetchone()[0])


# ---------------------------------------------------------------------------
# 1. Defaults, health, schema
# ---------------------------------------------------------------------------
def test_default_off_health_and_management_status(bridge_env):
    client = bridge_env.client
    admin = _register_admin(client)
    admin_headers = _bearer(admin["token"])
    created = _create_key(client, admin_headers, label="default-off", scopes=["read", "trade"])
    key_headers = _bearer(created["api_key"])

    health = client.get("/api/bridge/v1/health")
    assert health.status_code == 200, health.text
    body = health.json()
    assert body["ok"] is True and body["enabled"] is False
    assert body["api_version"] == "v1" and body["version"] == main_module.__version__
    assert body["schema"] == db.SCHEMA_VERSION == 14
    assert body["trading"]["available"] is False and body["trading"]["env_enabled"] is False
    assert body["trading"]["risk_ack_version"] == open_bridge.RISK_ACK_VERSION
    assert body["risk"]["version"] == open_bridge.RISK_ACK_VERSION
    assert "不构成投资建议" in body["risk"]["summary"] and "docs/RISK_DISCLAIMER.md" in body["risk"]["document"]

    # External surface is closed by default even with a valid key.
    for path, method in (
        ("/api/bridge/v1/accounts", "get"),
        ("/api/bridge/v1/accounts/" + created["key"]["id"], "get"),
        ("/api/bridge/v1/orders", "post"),
        ("/api/bridge/v1/signals/latest", "get"),
        ("/api/bridge/v1/research/high-board", "get"),
    ):
        resp = getattr(client, method)(path, headers=key_headers) if method == "get" else client.post(path, headers=key_headers, json={})
        _assert_error(resp, 403, "bridge_disabled")
    missing = client.get("/api/bridge/v1/accounts")
    _assert_error(missing, 403, "bridge_disabled")

    # Key management remains available behind the normal login session.
    status = client.get("/api/bridge/status", headers=admin_headers)
    assert status.status_code == 200, status.text
    st = status.json()
    assert st["external_api"]["enabled"] is False
    assert st["trading"]["effective"] is False
    assert {"bridge_disabled", "bridge_trading_env_disabled", "trading_disabled", "risk_ack_required"} <= set(st["trading"]["block_reasons"])
    assert st["keys"]["total"] == 1


def test_schema14_bridge_tables_and_legacy_upgrade(tmp_path, monkeypatch):
    legacy = tmp_path / "schema13_upgrade.db"
    monkeypatch.setattr(db, "DB_PATH", legacy)
    db.init_db()
    user, _ = auth.register_user("schema_user", "Schema!Pass#2026")
    created = acct.create_account({"name": "人工账本", "account_type": "manual_live", "broker": "测试券商", "account_no": "87654321", "initial_cash": 10000})
    with db.read_conn() as conn:
        tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
    assert {"api_keys", "bridge_settings", "bridge_accounts", "bridge_idempotency", "api_audit"} <= tables
    assert db.SCHEMA_VERSION == 14 and str(journal).lower() == "wal"

    # Simulate a schema-13 database: remove the new tables and the v14 migration row.
    raw = sqlite3.connect(str(legacy))
    try:
        for table in ("api_audit", "bridge_idempotency", "bridge_accounts", "bridge_settings", "api_keys"):
            raw.execute(f"DROP TABLE IF EXISTS {table}")
        raw.execute("DELETE FROM schema_migrations WHERE version>=14")
        raw.execute("INSERT OR IGNORE INTO schema_migrations(version,applied_at) VALUES (13,'2026-12-29T00:00:00+08:00')")
        raw.commit()
    finally:
        raw.close()
    db.init_db()
    with db.read_conn() as conn:
        tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
        kept_user = conn.execute("SELECT username FROM users WHERE id=?", (user["id"],)).fetchone()
        kept_account = conn.execute("SELECT name FROM accounts WHERE id=?", (created["id"],)).fetchone()
    assert {"api_keys", "bridge_settings", "bridge_accounts", "bridge_idempotency", "api_audit"} <= tables
    assert versions == [13, 14] and db.db_stats()["schema_version"] == 14
    assert kept_user["username"] == "schema_user" and kept_account["name"] == "人工账本"
    # Idempotent.
    db.init_db()
    with db.read_conn() as conn:
        assert [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()] == [13, 14]


# ---------------------------------------------------------------------------
# 2. API keys: auth, scopes, expiry, revocation, rotation
# ---------------------------------------------------------------------------
def test_api_key_auth_scopes_expiry_and_revocation(trading):
    client = trading.client
    user_headers = trading.user_headers
    aid = trading.account_id

    read_key = _create_key(client, user_headers, label="read-only", scopes=["read"])
    read_headers = _bearer(read_key["api_key"])
    trade_only = _create_key(client, user_headers, label="trade-only", scopes=["trade"])
    trade_only_headers = _bearer(trade_only["api_key"])

    # Missing / wrong key.
    body = _assert_error(client.get("/api/bridge/v1/accounts"), 401, "missing_api_key")
    assert body["disclaimer"]["version"] == open_bridge.RISK_ACK_VERSION
    _assert_error(client.get("/api/bridge/v1/accounts", headers={"Authorization": "Bearer qdb_wrong_key"}), 401, "invalid_api_key")
    _assert_error(client.get("/api/bridge/v1/accounts", headers={"X-API-Key": "not-a-key"}), 401, "invalid_api_key")
    conflict = client.get("/api/bridge/v1/accounts", headers={"Authorization": f"Bearer {read_key['api_key']}", "X-API-Key": "another-key"})
    _assert_error(conflict, 401, "conflicting_api_key_headers")
    # Authentication/scope runs before body validation: malformed bodies never bypass key checks.
    _assert_error(client.post("/api/bridge/v1/orders", json={"bad": "body"}), 401, "missing_api_key")
    _assert_error(client.post("/api/bridge/v1/orders", headers=read_headers, json={"bad": "body"}), 403, "insufficient_scope")

    # read scope can read; X-API-Key header also works.
    listed = client.get("/api/bridge/v1/accounts", headers=read_headers)
    assert listed.status_code == 200, listed.text
    accounts = listed.json()["accounts"]
    assert [a["id"] for a in accounts] == [aid]
    assert accounts[0]["account_type"] == "qmt_real"
    detail = client.get(f"/api/bridge/v1/accounts/{aid}", headers={"X-API-Key": read_key["api_key"]})
    assert detail.status_code == 200, detail.text
    assert detail.json()["account"]["available_cash"] == 100000.0
    for secret in ("12345678", str(trading.qmt_dir), read_key["api_key"]):
        assert secret not in listed.text and secret not in detail.text

    # read key cannot trade; trade-only key cannot read.
    _assert_error(client.post("/api/bridge/v1/orders", headers=read_headers, json=_order_body(aid, client_order_id="scope-1", dry_run=True)), 403, "insufficient_scope")
    _assert_error(client.get("/api/bridge/v1/accounts", headers=trade_only_headers), 403, "insufficient_scope")
    dry = client.post("/api/bridge/v1/orders", headers=trade_only_headers, json=_order_body(aid, client_order_id="scope-2", dry_run=True))
    assert dry.status_code == 200, dry.text

    # last_used_at was updated for a real key use.
    with db.read_conn() as conn:
        row = conn.execute("SELECT last_used_at, key_hash FROM api_keys WHERE id=?", (read_key["key"]["id"],)).fetchone()
    assert row["last_used_at"] and row["key_hash"] == hashlib.sha256(read_key["api_key"].encode()).hexdigest()

    # Expired key.
    expired = _create_key(client, user_headers, label="expiring", scopes=["read"], expires_in_days=1)
    with db.write_conn() as conn:
        conn.execute("UPDATE api_keys SET expires_at='2020-01-01T00:00:00+08:00' WHERE id=?", (expired["key"]["id"],))
    _assert_error(client.get("/api/bridge/v1/accounts", headers=_bearer(expired["api_key"])), 401, "api_key_expired")

    # Revoked key.
    revoke = client.delete(f"/api/bridge/keys/{read_key['key']['id']}", headers=user_headers)
    assert revoke.status_code == 200, revoke.text
    assert revoke.json()["key"]["status"] == "revoked"
    _assert_error(client.get("/api/bridge/v1/accounts", headers=read_headers), 401, "api_key_revoked")

    listed_keys = client.get("/api/bridge/keys", headers=user_headers)
    assert listed_keys.status_code == 200
    statuses = {k["id"]: k["status"] for k in listed_keys.json()["keys"]}
    assert statuses[read_key["key"]["id"]] == "revoked" and statuses[expired["key"]["id"]] == "expired"


def test_key_rotation_ownership_and_no_plaintext_storage(trading):
    client = trading.client
    user_headers = trading.user_headers
    key = _create_key(client, user_headers, label="rotate-me", scopes=["read"])
    old_plain = key["api_key"]
    key_id = key["key"]["id"]
    assert old_plain.startswith("qdb_") and key["key"]["key_prefix"] == old_plain[:12]

    # The DB stores only a SHA-256 hash + prefix, never the plaintext.
    with db.read_conn() as conn:
        row = conn.execute("SELECT * FROM api_keys WHERE id=?", (key_id,)).fetchone()
    row_dict = dict(row)
    assert row_dict["key_hash"] == hashlib.sha256(old_plain.encode()).hexdigest()
    assert old_plain not in json.dumps(row_dict, ensure_ascii=False)
    listed = client.get("/api/bridge/keys", headers=user_headers)
    assert old_plain not in listed.text and "key_hash" not in listed.text and row_dict["key_hash"] not in listed.text

    rotated = client.post(f"/api/bridge/keys/{key_id}/rotate", headers=user_headers, json={"expires_in_days": 7})
    assert rotated.status_code == 200, rotated.text
    new_plain = rotated.json()["api_key"]
    assert new_plain != old_plain and rotated.json()["key"]["id"] == key_id
    _assert_error(client.get("/api/bridge/v1/accounts", headers=_bearer(old_plain)), 401, "invalid_api_key")
    assert client.get("/api/bridge/v1/accounts", headers=_bearer(new_plain)).status_code == 200

    # Another user cannot rotate or revoke this key.
    admin = trading.admin
    other = _create_user(admin["user"], "key_other", PWD_USER2)
    other_headers = _bearer(other["token"])
    _assert_error(client.post(f"/api/bridge/keys/{key_id}/rotate", headers=other_headers, json={}), 404, "key_not_found")
    _assert_error(client.delete(f"/api/bridge/keys/{key_id}", headers=other_headers), 404, "key_not_found")

    # Revoked keys cannot be rotated; admin can revoke any key.
    admin_revoke = client.delete(f"/api/admin/bridge/keys/{key_id}", headers=trading.admin_headers)
    assert admin_revoke.status_code == 200, admin_revoke.text
    _assert_error(client.post(f"/api/bridge/keys/{key_id}/rotate", headers=user_headers, json={}), 409, "key_revoked")
    _assert_error(client.get("/api/bridge/v1/accounts", headers=_bearer(new_plain)), 401, "api_key_revoked")

    with db.read_conn() as conn:
        events = [r["event"] for r in conn.execute("SELECT event FROM audit_logs WHERE event LIKE 'bridge.%' ORDER BY id").fetchall()]
        payloads = "\n".join(r["payload_json"] for r in conn.execute("SELECT payload_json FROM audit_logs WHERE event LIKE 'bridge.%'").fetchall())
    assert {"bridge.key_created", "bridge.key_rotated", "bridge.key_revoked"} <= set(events)
    assert old_plain not in payloads and new_plain not in payloads
    assert db.verify_audit_chain()["ok"] is True


def test_ip_allowlist_and_bad_ip_configuration(trading, monkeypatch):
    client = trading.client
    bad = client.post("/api/bridge/keys", headers=trading.user_headers, json={"label": "bad-ip", "scopes": ["read"], "allowed_ips": ["not-an-ip"]})
    _assert_error(bad, 400, "invalid_allowed_ip")
    key = _create_key(client, trading.user_headers, label="ip-key", scopes=["read"], allowed_ips=["203.0.113.0/24"])
    headers = _bearer(key["api_key"])
    # Without proxy trust, TestClient's peer "testclient" is not in the CIDR.
    _assert_error(client.get("/api/bridge/v1/accounts", headers=headers), 403, "ip_not_allowed")
    monkeypatch.setenv("QUANTDESK_BRIDGE_TRUST_PROXY", "1")
    assert client.get("/api/bridge/v1/accounts", headers={**headers, "X-Forwarded-For": "203.0.113.9"}).status_code == 200
    _assert_error(client.get("/api/bridge/v1/accounts", headers={**headers, "X-Forwarded-For": "198.51.100.9"}), 403, "ip_not_allowed")


# ---------------------------------------------------------------------------
# 3. Risk acknowledgement, user/global/env kill switches
# ---------------------------------------------------------------------------
def test_risk_ack_and_kill_switches(trading, monkeypatch):
    client = trading.client
    user_headers = trading.user_headers
    key_headers = trading.trade_headers
    aid = trading.account_id
    dry = _order_body(aid, client_order_id="gate-1", dry_run=True)

    assert client.post("/api/bridge/v1/orders", headers=key_headers, json=dry).status_code == 200

    # User-level one-click disable rejects dry-run and real orders.
    disabled = client.post("/api/bridge/trading/disable", headers=user_headers)
    assert disabled.status_code == 200 and disabled.json()["effective"] is False
    _assert_error(client.post("/api/bridge/v1/orders", headers=key_headers, json=dry), 403, "trading_disabled")

    # Missing/old risk ack blocks enabling and ordering.
    with db.write_conn() as conn:
        conn.execute("UPDATE bridge_settings SET risk_ack_version='', risk_ack_at=NULL, trading_enabled=1 WHERE user_id=?", (trading.user["user"]["id"],))
    _assert_error(client.post("/api/bridge/v1/orders", headers=key_headers, json=dry), 403, "risk_ack_required")
    _assert_error(client.post("/api/bridge/trading/enable", headers=user_headers), 403, "risk_ack_required")
    _assert_error(client.post("/api/bridge/trading/ack", headers=user_headers, json={"ack_version": open_bridge.RISK_ACK_VERSION, "confirm": False}), 400, "risk_ack_not_confirmed")
    _assert_error(client.post("/api/bridge/trading/ack", headers=user_headers, json={"ack_version": "old-version", "confirm": True}), 400, "risk_ack_version_mismatch")
    ack = client.post("/api/bridge/trading/ack", headers=user_headers, json={"ack_version": open_bridge.RISK_ACK_VERSION, "confirm": True})
    assert ack.status_code == 200, ack.text
    enable = client.post("/api/bridge/trading/enable", headers=user_headers)
    assert enable.status_code == 200 and enable.json()["effective"] is True
    assert client.post("/api/bridge/v1/orders", headers=key_headers, json=dry).status_code == 200

    # Process-level env gate.
    monkeypatch.setenv("QUANTDESK_BRIDGE_TRADING", "0")
    _assert_error(client.post("/api/bridge/v1/orders", headers=key_headers, json=dry), 403, "bridge_trading_env_disabled")
    status = client.get("/api/bridge/status", headers=user_headers).json()
    assert "bridge_trading_env_disabled" in status["trading"]["block_reasons"]
    monkeypatch.setenv("QUANTDESK_BRIDGE_TRADING", "1")
    assert client.post("/api/bridge/v1/orders", headers=key_headers, json=dry).status_code == 200

    # Administrator global emergency switch (kill switch).
    kill = client.post("/api/admin/bridge/trading", headers=trading.admin_headers, json={"enabled": False})
    assert kill.status_code == 200, kill.text
    assert kill.json()["global_trading_enabled"] is False and kill.json()["effective_process_trading"] is False
    _assert_error(client.post("/api/bridge/v1/orders", headers=key_headers, json=dry), 403, "bridge_trading_kill_switch")
    order = client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="gate-real", dry_run=False))
    _assert_error(order, 403, "bridge_trading_kill_switch")
    cancel = client.post("/api/bridge/v1/orders/qord_missing/cancel", headers=key_headers, json={"reason": "kill"})
    _assert_error(cancel, 403, "bridge_trading_kill_switch")
    restore = client.post("/api/admin/bridge/trading", headers=trading.admin_headers, json={"enabled": True})
    assert restore.status_code == 200 and restore.json()["global_trading_enabled"] is True
    assert client.post("/api/bridge/v1/orders", headers=key_headers, json=dry).status_code == 200
    assert _orders_count() == 0

    # Non-admin cannot use the global switch or limits endpoints.
    assert client.post("/api/admin/bridge/trading", headers=user_headers, json={"enabled": False}).status_code == 403
    assert client.patch("/api/admin/bridge/limits", headers=user_headers, json={"max_order_amount": 20000}).status_code == 403

    # Management status explains the gates and the ack metadata.
    st = client.get("/api/bridge/status", headers=user_headers).json()
    assert st["trading"]["risk_ack_current"] is True
    assert st["trading"]["risk_ack_at"] and st["trading"]["risk_ack_source"] == "session_api"
    assert st["trading"]["required_risk_ack_version"] == open_bridge.RISK_ACK_VERSION
    with db.read_conn() as conn:
        payloads = [json.loads(r["payload_json"]) for r in conn.execute("SELECT payload_json FROM audit_logs WHERE event IN ('bridge.risk_ack','bridge.trading_enabled','bridge.trading_disabled','bridge.global_trading_disabled','bridge.global_trading_enabled')").fetchall()]
    assert any(p.get("ack_version") == open_bridge.RISK_ACK_VERSION and p.get("source") == "session_api" and p.get("user_id") for p in payloads)
    assert any(p.get("actor_user_id") == trading.admin["user"]["id"] and p.get("enabled") is False for p in payloads)


# ---------------------------------------------------------------------------
# 4. Ownership / QMT-only / admin binding
# ---------------------------------------------------------------------------
def test_account_and_order_ownership_and_qmt_only(trading, bridge_env):
    client = trading.client
    admin = trading.admin
    other = _create_user(admin["user"], "iso_user", PWD_USER2)
    other_headers = _bearer(other["token"])
    other_read = _create_key(client, other_headers, label="other-read", scopes=["read"])
    other_trade = _create_key(client, other_headers, label="other-trade", scopes=["read", "trade"])
    other_read_headers = _bearer(other_read["api_key"])
    other_trade_headers = _bearer(other_trade["api_key"])
    _ack_and_enable(client, other_headers)
    admin_key = _create_key(client, trading.admin_headers, label="admin-key", scopes=["read", "trade"])
    admin_key_headers = _bearer(admin_key["api_key"])
    aid = trading.account_id

    # Unbound user sees nothing and cannot touch the other user's account.
    empty = client.get("/api/bridge/v1/accounts", headers=other_read_headers)
    assert empty.status_code == 200 and empty.json()["accounts"] == []
    _assert_error(client.get(f"/api/bridge/v1/accounts/{aid}", headers=other_read_headers), 403, "account_not_owned")
    _assert_error(client.post(f"/api/bridge/v1/accounts/{aid}/sync", headers=other_read_headers), 403, "account_not_owned")
    _assert_error(client.post("/api/bridge/v1/orders", headers=other_trade_headers, json=_order_body(aid, client_order_id="steal-1", dry_run=True)), 403, "account_not_owned")
    # Even the administrator's API key cannot access an account bound to another user.
    _assert_error(client.get(f"/api/bridge/v1/accounts/{aid}", headers=admin_key_headers), 403, "account_not_owned")

    # manual_live / paper / sim accounts cannot be bound to the bridge.
    manual = acct.create_account({"name": "人工账本", "account_type": "manual_live", "broker": "测试券商", "account_no": "22334455", "initial_cash": 10000})
    bad_bind = client.patch(f"/api/admin/bridge/accounts/{manual['id']}", headers=trading.admin_headers, json={"user_id": other["user"]["id"]})
    _assert_error(bad_bind, 400, "account_type_not_allowed")

    # An unbound QMT account is not visible either, and cannot be ordered on.
    unbound = acct.create_account({"name": "未绑定QMT", "account_type": "qmt_real", "broker": "测试券商", "account_no": "33445566", "qmt_path": str(trading.qmt_dir), "qmt_account_type": "STOCK"})
    _assert_error(client.get(f"/api/bridge/v1/accounts/{unbound['id']}", headers=other_read_headers), 403, "account_not_owned")
    _assert_error(client.post("/api/bridge/v1/orders", headers=other_trade_headers, json=_order_body(unbound["id"], client_order_id="steal-2", dry_run=True)), 403, "account_not_owned")
    _assert_error(client.patch(f"/api/admin/bridge/accounts/{unbound['id']}", headers=trading.admin_headers, json={"user_id": "usr_does_not_exist"}), 404, "user_not_found")

    # Admin binds a second QMT account to the other user; isolation still holds both ways.
    second = acct.create_account({"name": "第二QMT", "account_type": "qmt_real", "broker": "测试券商", "account_no": "44556677", "qmt_path": str(trading.qmt_dir), "qmt_account_type": "STOCK"})
    bind = client.patch(f"/api/admin/bridge/accounts/{second['id']}", headers=trading.admin_headers, json={"user_id": other["user"]["id"]})
    assert bind.status_code == 200, bind.text
    broker_service.sync_qmt_account(second["id"])
    other_list = client.get("/api/bridge/v1/accounts", headers=other_read_headers)
    assert [a["id"] for a in other_list.json()["accounts"]] == [second["id"]]
    owner_list = client.get("/api/bridge/v1/accounts", headers=trading.trade_headers)
    assert [a["id"] for a in owner_list.json()["accounts"]] == [aid]

    # Order ownership is checked for cancel/get.
    created = client.post("/api/bridge/v1/orders", headers=trading.trade_headers, json=_order_body(aid, client_order_id="owner-order"))
    assert created.status_code == 200, created.text
    order_id = created.json()["order_id"]
    _assert_error(client.get(f"/api/bridge/v1/orders/{order_id}", headers=other_read_headers), 403, "order_not_owned")
    _assert_error(client.post(f"/api/bridge/v1/orders/{order_id}/cancel", headers=other_trade_headers, json={"reason": "hijack"}), 403, "order_not_owned")
    _assert_error(client.get("/api/bridge/v1/orders/qord_does_not_exist", headers=other_read_headers), 404, "order_not_found")
    # Unbind removes access immediately.
    unbind = client.patch(f"/api/admin/bridge/accounts/{second['id']}", headers=trading.admin_headers, json={"user_id": None})
    assert unbind.status_code == 200 and unbind.json()["bound_user_id"] is None
    _assert_error(client.get(f"/api/bridge/v1/accounts/{second['id']}", headers=other_read_headers), 403, "account_not_owned")


# ---------------------------------------------------------------------------
# 5. dry_run / FakeQmt success / idempotency / cancel
# ---------------------------------------------------------------------------
def test_dry_run_fake_qmt_success_idempotency_and_cancel(trading):
    client = trading.client
    key_headers = trading.trade_headers
    aid = trading.account_id
    st = trading.fake_state
    assert _orders_count() == 0 and _idem_count() == 0

    dry_body = _order_body(aid, client_order_id="dry-1", dry_run=True)
    dry = client.post("/api/bridge/v1/orders", headers=key_headers, json=dry_body)
    assert dry.status_code == 200, dry.text
    dry_json = dry.json()
    assert dry_json["ok"] is True and dry_json["dry_run"] is True and dry_json["validated"] is True and dry_json["would_submit"] is True
    assert dry_json["risk"]["estimated_fee"] > 0 and dry_json["order"]["order_type"] == "LIMIT"
    assert dry_json["disclaimer"]["version"] == open_bridge.RISK_ACK_VERSION
    assert "以券商回报为准" in dry_json["notice"] and "以券商回报为准" in dry_json["disclaimer"]["broker_of_record"] + dry_json["disclaimer"]["notice"]
    assert st["submitted"] == [] and _orders_count() == 0 and _idem_count() == 0
    assert "12345678" not in dry.text and str(trading.qmt_dir) not in dry.text

    real_body = _order_body(aid, client_order_id="ord-1")
    real = client.post("/api/bridge/v1/orders", headers=key_headers, json=real_body)
    assert real.status_code == 200, real.text
    real_json = real.json()
    assert real_json["ok"] is True and real_json["status"] == "submitted" and real_json["broker_order_id"] == 9001
    assert real_json["order_id"].startswith("qord_") and real_json["idempotent_replay"] is False
    assert real_json["disclaimer"]["version"] == open_bridge.RISK_ACK_VERSION
    assert "以券商回报为准" in real_json["notice"]
    assert real_json["usage_today"]["orders"] == 1
    assert len(st["submitted"]) == 1 and st["submitted"][0]["remark"] == real_json["order_id"]
    assert _orders_count() == 1 and _idem_count() == 1
    with db.read_conn() as conn:
        order_row = conn.execute("SELECT * FROM orders WHERE id=?", (real_json["order_id"],)).fetchone()
        fills = conn.execute("SELECT COUNT(*) FROM fills").fetchone()[0]
        positions = conn.execute("SELECT COUNT(*) FROM broker_positions").fetchone()[0]
    assert order_row["source"] == "bridge_api" and order_row["status"] == "submitted" and order_row["filled_shares"] == 0
    assert fills == 0 and positions == 0  # no fabricated fill/position
    for secret in ("12345678", str(trading.qmt_dir), trading.trade_key["api_key"]):
        assert secret not in real.text

    # Same user + client_order_id + payload -> same stored result, no second broker call.
    replay = client.post("/api/bridge/v1/orders", headers=key_headers, json=real_body)
    assert replay.status_code == 200, replay.text
    replay_json = replay.json()
    assert replay_json["idempotent_replay"] is True and replay_json["order_id"] == real_json["order_id"]
    assert len(st["submitted"]) == 1 and _orders_count() == 1 and _idem_count() == 1

    # Same client_order_id with a different payload is a conflict and never submits.
    conflict_body = {**real_body, "price": 5.5}
    _assert_error(client.post("/api/bridge/v1/orders", headers=key_headers, json=conflict_body), 409, "idempotency_conflict")
    assert len(st["submitted"]) == 1 and _orders_count() == 1

    # A new client_order_id is a new order; dry-run is still not counted.
    second = client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="ord-2", price=5.2))
    assert second.status_code == 200, second.text
    assert second.json()["order_id"] != real_json["order_id"] and len(st["submitted"]) == 2 and _orders_count() == 2
    dry_again = client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="dry-2", dry_run=True))
    assert dry_again.status_code == 200 and _orders_count() == 2 and _idem_count() == 2

    # GET order ownership + status.
    got = client.get(f"/api/bridge/v1/orders/{real_json['order_id']}", headers=key_headers)
    assert got.status_code == 200, got.text
    order_json = got.json()["order"]
    assert order_json["client_order_id"] == "ord-1" and order_json["status"] == "submitted"
    assert order_json["broker_order_id"] == "9001"
    assert "12345678" not in got.text and "plan_json" not in got.text and "risk_json" not in got.text

    # Cancel via the bridge: FakeQmtClient marks the broker order canceled, sync mirrors it.
    cancel = client.post(f"/api/bridge/v1/orders/{real_json['order_id']}/cancel", headers=key_headers, json={"reason": "unit cancel"})
    assert cancel.status_code == 200, cancel.text
    cancel_json = cancel.json()
    assert cancel_json["ok"] is True and cancel_json["status"] == "cancel_requested" and cancel_json["broker_response_required"] is True
    assert "以券商回报为准" in cancel_json["notice"]
    assert st["cancels"] == ["9001"] and st["orders"][0]["order_status"] == 54
    got2 = client.get(f"/api/bridge/v1/orders/{real_json['order_id']}", headers=key_headers)
    assert got2.json()["order"]["status"] == "canceled"
    # A replay after cancel still returns the original stored result and never re-submits.
    replay_after_cancel = client.post("/api/bridge/v1/orders", headers=key_headers, json=real_body)
    assert replay_after_cancel.status_code == 200 and replay_after_cancel.json()["idempotent_replay"] is True
    assert len(st["submitted"]) == 2
    # Canceling a canceled order is rejected (no automatic retry).
    _assert_error(client.post(f"/api/bridge/v1/orders/{real_json['order_id']}/cancel", headers=key_headers, json={"reason": "again"}), 409, "order_not_cancelable")

    # Audit trail: hash chain + api_audit with user/key attribution.
    with db.read_conn() as conn:
        events = [r["event"] for r in conn.execute("SELECT event FROM audit_logs ORDER BY id").fetchall()]
        api_rows = conn.execute("SELECT * FROM api_audit ORDER BY id").fetchall()
        payloads = "\n".join(r["payload_json"] for r in conn.execute("SELECT payload_json FROM audit_logs WHERE event LIKE 'bridge.%'").fetchall())
    assert {"bridge.order_dry_run", "bridge.order_submitted", "bridge.cancel_requested"} <= set(events)
    assert db.verify_audit_chain()["ok"] is True
    assert api_rows and all(r["user_id"] for r in api_rows)
    assert any(r["key_id"] == trading.trade_key["key"]["id"] and r["status"] == 200 and r["path"] == "/api/bridge/v1/orders" for r in api_rows)
    assert trading.trade_key["api_key"] not in payloads and "12345678" not in payloads and str(trading.qmt_dir) not in payloads


# ---------------------------------------------------------------------------
# 6. Order validation and risk limits
# ---------------------------------------------------------------------------
def test_order_parameters_lot_rules_and_limit_enforcement(trading):
    client = trading.client
    key_headers = trading.trade_headers
    aid = trading.account_id

    _assert_error(client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="bad-sym", symbol="830799", dry_run=True)), 400, "invalid_symbol")
    bad_type = client.post("/api/bridge/v1/orders", headers=key_headers, json={**_order_body(aid, client_order_id="market-1", dry_run=True), "order_type": "MARKET"})
    _assert_error(bad_type, 422, "invalid_request")
    _assert_error(client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="bad-lot", shares=150, dry_run=True)), 400, "invalid_lot_size")
    _assert_error(client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="bad-star", symbol="sh688256", shares=100, dry_run=True)), 400, "invalid_lot_size")
    star_ok = client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="star-ok", symbol="sh688256", shares=201, dry_run=True))
    assert star_ok.status_code == 200, star_ok.text
    _assert_error(client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="max-amount", shares=100, price=200.0, dry_run=True)), 400, "risk_max_order_amount")

    # Raise limits: 6000 * 4 = 24,000 <= 25% of 100,000 equity, 7000 * 4 = 28,000 > bridge cap.
    limits_resp = client.patch("/api/admin/bridge/limits", headers=trading.admin_headers, json={"max_order_amount": 30000, "max_daily_amount": 100000})
    assert limits_resp.status_code == 200, limits_resp.text
    assert limits_resp.json()["limits"]["max_order_amount"] == 30000.0
    ok_big = client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="cap-ok", shares=6000, price=4.0, dry_run=True))
    assert ok_big.status_code == 200, ok_big.text
    _assert_error(client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="cap-bad", shares=7000, price=4.0, dry_run=True)), 400, "risk_position_concentration")

    # With bridge limit relaxed, the account automation 25% single-stock cap still applies.
    client.patch("/api/admin/bridge/limits", headers=trading.admin_headers, json={"max_position_pct": 50})
    _assert_error(client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="account-cap", shares=7000, price=4.0, dry_run=True)), 400, "risk_account_position_cap")

    # Insufficient cash (available_cash 500; 100 * 5 + fee > 500).
    st = trading.fake_state
    st["asset"].update({"available_cash": 500.0, "cash": 500.0})
    sync = client.post(f"/api/bridge/v1/accounts/{aid}/sync", headers=key_headers)
    assert sync.status_code == 200, sync.text
    _assert_error(client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="no-cash", shares=100, price=5.0, dry_run=True)), 400, "risk_insufficient_funds")

    # Sell checks: no position -> insufficient; position with T+1 locked -> insufficient; unlocked -> OK.
    open_bridge.reset_rate_limits()  # this test intentionally exercises many trade dry-runs
    st["asset"].update({"available_cash": 100000.0, "cash": 100000.0, "total_asset": 100000.0})
    _assert_error(client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="no-pos", side="sell", shares=100, price=5.0, dry_run=True)), 400, "risk_insufficient_position")
    st["positions"] = [
        {
            "account_id": "12345678",
            "stock_code": "000088.SZ",
            "volume": 100,
            "can_use_volume": 0,
            "frozen_volume": 0,
            "open_price": 5.0,
            "market_value": 500.0,
            "avg_price": 5.0,
            "last_price": 5.0,
            "instrument_name": "测试股份",
            "yesterday_volume": 0,
            "on_road_volume": 0,
            "direction": 48,
        }
    ]
    assert client.post(f"/api/bridge/v1/accounts/{aid}/sync", headers=key_headers).status_code == 200
    _assert_error(client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="t1-locked", side="sell", shares=100, price=5.0, dry_run=True)), 400, "risk_insufficient_position")
    st["positions"][0]["can_use_volume"] = 100
    assert client.post(f"/api/bridge/v1/accounts/{aid}/sync", headers=key_headers).status_code == 200
    sell_ok = client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="t1-ok", side="sell", shares=100, price=5.0, dry_run=True))
    assert sell_ok.status_code == 200, sell_ok.text
    assert sell_ok.json()["risk"]["available_to_sell"] == 100
    assert _orders_count() == 0


def test_account_not_synced_and_bad_account_config(trading):
    client = trading.client
    idem_before = _idem_count()
    fresh = acct.create_account({"name": "未同步QMT", "account_type": "qmt_real", "broker": "测试券商", "account_no": "55667788", "qmt_path": str(trading.qmt_dir), "qmt_account_type": "STOCK"})
    bind = client.patch(f"/api/admin/bridge/accounts/{fresh['id']}", headers=trading.admin_headers, json={"user_id": trading.user["user"]["id"]})
    assert bind.status_code == 200
    _assert_error(client.post("/api/bridge/v1/orders", headers=trading.trade_headers, json=_order_body(fresh["id"], client_order_id="not-synced", dry_run=True)), 409, "account_not_synced")
    real = client.post("/api/bridge/v1/orders", headers=trading.trade_headers, json=_order_body(fresh["id"], client_order_id="not-synced-real"))
    _assert_error(real, 409, "account_not_synced")
    # Nothing was sent, no order / idempotency row was created.
    assert _orders_count() == 0 and _idem_count() == idem_before and trading.fake_state["submitted"] == []

    # Corrupt the account config in DB: validation fails closed before any broker call.
    with db.write_conn() as conn:
        conn.execute("UPDATE accounts SET meta_json='{}' WHERE id=?", (trading.account_id,))
    _assert_error(client.post("/api/bridge/v1/orders", headers=trading.trade_headers, json=_order_body(trading.account_id, client_order_id="bad-config", dry_run=True)), 409, "account_config_invalid")


# ---------------------------------------------------------------------------
# 7. Daily limits and rate limits
# ---------------------------------------------------------------------------
def test_daily_limits_and_rate_limits(trading):
    client = trading.client
    key_headers = trading.trade_headers
    aid = trading.account_id

    client.patch("/api/admin/bridge/limits", headers=trading.admin_headers, json={"max_daily_orders": 1})
    first = client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="daily-1", price=5.0))
    assert first.status_code == 200, first.text
    second = client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="daily-2", price=5.0))
    _assert_error(second, 429, "risk_daily_order_limit")
    assert second.headers.get("retry-after") and len(trading.fake_state["submitted"]) == 1

    # Raise order count, lower daily amount: used 500; a 6000 order would exceed 6000.
    client.patch("/api/admin/bridge/limits", headers=trading.admin_headers, json={"max_daily_orders": 10, "max_daily_amount": 6000})
    too_big = client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="daily-3", shares=100, price=60.0))
    _assert_error(too_big, 429, "risk_daily_amount_limit")
    fits = client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="daily-4", shares=100, price=50.0))
    assert fits.status_code == 200, fits.text
    assert len(trading.fake_state["submitted"]) == 2

    # Trade-rate limit: 2 trade requests/min -> the third is rejected before any processing.
    client.patch("/api/admin/bridge/limits", headers=trading.admin_headers, json={"trade_requests_per_minute": 2})
    open_bridge.reset_rate_limits()
    for idx in range(2):
        ok = client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id=f"rate-dry-{idx}", dry_run=True))
        assert ok.status_code == 200, ok.text
    limited = client.post("/api/bridge/v1/orders", headers=key_headers, json=_order_body(aid, client_order_id="rate-dry-3", dry_run=True))
    _assert_error(limited, 429, "rate_limited")
    assert limited.headers.get("retry-after")

    # Failed-auth throttle (30/min/IP) returns 429 without DB lookup.
    open_bridge.reset_rate_limits()
    for _ in range(30):
        bad = client.get("/api/bridge/v1/accounts", headers={"Authorization": "Bearer wrong-key"})
        assert bad.status_code == 401
    blocked = client.get("/api/bridge/v1/accounts", headers={"Authorization": "Bearer wrong-key"})
    _assert_error(blocked, 429, "rate_limited")
    open_bridge.reset_rate_limits()


# ---------------------------------------------------------------------------
# 8. QMT failure modes: never fabricate, idempotent failure replay
# ---------------------------------------------------------------------------
def test_qmt_unavailable_fail_closed_and_idempotent_failure(trading):
    client = trading.client
    key_headers = trading.trade_headers
    aid = trading.account_id
    st = trading.fake_state
    st["fail_connect"] = True
    st["fail_message"] = "QMT 终端连接失败（返回码 -1）；userdata_mini 目录 D:\\Secret\\12345678\\userdata_mini"
    before_connect = int(st["connect_attempts"])

    body = _order_body(aid, client_order_id="qmt-fail-1")
    failed = client.post("/api/bridge/v1/orders", headers=key_headers, json=body)
    err = _assert_error(failed, 503, "qmt_unavailable")
    details = err["error"]["details"]
    assert details["retryable"] is False and details["may_have_reached_broker"] is False and details["status"] == "failed"
    assert details["order_id"] and details["client_order_id"] == "qmt-fail-1"
    assert "D:\\Secret" not in failed.text and "12345678" not in failed.text and trading.trade_key["api_key"] not in failed.text
    assert "<path>" in err["error"]["message"] or "****" in err["error"]["message"]
    assert int(st["connect_attempts"]) == before_connect + 1
    with db.read_conn() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id=?", (details["order_id"],)).fetchone()
        fills = conn.execute("SELECT COUNT(*) FROM fills").fetchone()[0]
        positions = conn.execute("SELECT COUNT(*) FROM broker_positions").fetchone()[0]
        idem = conn.execute("SELECT * FROM bridge_idempotency WHERE client_order_id='qmt-fail-1'").fetchone()
    assert order["status"] == "failed" and fills == 0 and positions == 0
    assert idem["status"] == "failed" and idem["http_status"] == 503 and idem["error_code"] == "qmt_unavailable"

    # Replaying the same client_order_id returns the same failure and does not touch QMT again.
    replay = client.post("/api/bridge/v1/orders", headers=key_headers, json=body)
    replay_err = _assert_error(replay, 503, "qmt_unavailable")
    assert replay.json()["idempotent_replay"] is True
    assert replay_err["error"]["details"]["order_id"] == details["order_id"]
    assert int(st["connect_attempts"]) == before_connect + 1
    assert _orders_count() == 1


def test_qmt_not_installed_fail_closed(trading, monkeypatch):
    client = trading.client

    class MissingXtquantClient:
        def __init__(self, cfg, timeout=8.0):  # noqa: ARG002
            self.cfg = cfg

        def connect(self):
            raise QmtError("未安装 xtquant。请执行 pip install xtquant，并且仅使用券商官方授权渠道。")

        def close(self):
            pass

    monkeypatch.setattr(broker_service, "QmtClient", MissingXtquantClient)
    resp = client.post(
        "/api/bridge/v1/orders",
        headers=trading.trade_headers,
        json=_order_body(trading.account_id, client_order_id="no-xtquant"),
    )
    err = _assert_error(resp, 503, "qmt_unavailable")
    assert err["error"]["details"]["status"] == "failed" and err["error"]["details"]["retryable"] is False
    with db.read_conn() as conn:
        order = conn.execute("SELECT status, filled_shares FROM orders WHERE id=?", (err["error"]["details"]["order_id"],)).fetchone()
        fills = conn.execute("SELECT COUNT(*) FROM fills").fetchone()[0]
        positions = conn.execute("SELECT COUNT(*) FROM broker_positions").fetchone()[0]
    assert order["status"] == "failed" and order["filled_shares"] == 0 and fills == 0 and positions == 0


def test_unknown_order_status_warns_no_retry(trading, monkeypatch):
    """If QMT raises an ambiguous error, broker_service marks the order unknown; bridge must say so."""

    client = trading.client
    st = trading.fake_state
    st["fail_submit"] = "socket timeout while waiting for broker acknowledgment"

    resp = client.post(
        "/api/bridge/v1/orders",
        headers=trading.trade_headers,
        json=_order_body(trading.account_id, client_order_id="unknown-1"),
    )
    # broker_service classifies non-ValueError/non-rejection failures as ``unknown``.
    err = _assert_error(resp, 502, "qmt_order_status_unknown")
    assert err["error"]["details"]["status"] == "unknown" and err["error"]["details"]["may_have_reached_broker"] is True
    assert "请勿重复下单" in err["error"]["message"]
    assert _idem_count() == 1


# ---------------------------------------------------------------------------
# 9. Admin overview / audit privacy / signals
# ---------------------------------------------------------------------------
def test_admin_overview_limits_validation_and_audit_privacy(trading):
    client = trading.client
    admin_headers = trading.admin_headers
    user_headers = trading.user_headers

    bad_limit = client.patch("/api/admin/bridge/limits", headers=admin_headers, json={"max_order_amount": 1})
    _assert_error(bad_limit, 422, "invalid_request")
    bad_limit2 = client.patch("/api/admin/bridge/limits", headers=admin_headers, json={"unknown_field": 1})
    _assert_error(bad_limit2, 422, "invalid_request")
    good_limit = client.patch("/api/admin/bridge/limits", headers=admin_headers, json={"max_daily_orders": 7, "max_position_pct": 30})
    assert good_limit.status_code == 200 and good_limit.json()["limits"]["max_daily_orders"] == 7
    assert client.get("/api/bridge/status", headers=user_headers).json()["limits"]["max_position_pct"] == 30.0

    overview = client.get("/api/admin/bridge/overview", headers=admin_headers)
    assert overview.status_code == 200, overview.text
    ov = overview.json()
    assert ov["environment"]["open_bridge_enabled"] is True
    assert ov["environment"]["global_trading_enabled"] is True
    assert ov["bindings"] and ov["bindings"][0]["account_id"] == trading.account_id
    assert ov["keys"] and all("key_hash" not in k for k in ov["keys"])
    assert trading.trade_key["api_key"] not in overview.text
    assert "12345678" not in overview.text
    assert any(s["user_id"] == trading.user["user"]["id"] and s["trading_enabled"] and s["risk_ack_current"] for s in ov["user_settings"])

    own_audit = client.get("/api/bridge/audit?limit=100", headers=user_headers)
    assert own_audit.status_code == 200, own_audit.text
    audit_json = own_audit.json()
    assert audit_json["audit_chain"]["ok"] is True
    assert audit_json["api_audit"] and all(r["user_id"] == trading.user["user"]["id"] for r in audit_json["api_audit"])
    events = {e["event"] for e in audit_json["events"]}
    assert {"bridge.risk_ack", "bridge.trading_enabled", "bridge.key_created"} <= events
    assert trading.trade_key["api_key"] not in own_audit.text
    assert "12345678" not in own_audit.text

    # External API responses never include the full key, full funding account, or terminal path.
    detail = client.get(f"/api/bridge/v1/accounts/{trading.account_id}", headers=trading.trade_headers)
    assert detail.status_code == 200
    for secret in ("12345678", str(trading.qmt_dir), trading.trade_key["api_key"], "userdata_mini"):
        assert secret not in detail.text
    keys_list = client.get("/api/bridge/keys", headers=user_headers)
    assert trading.trade_key["api_key"] not in keys_list.text


def test_signals_latest_only_returns_own_plans(trading):
    client = trading.client
    admin = trading.admin
    other = _create_user(admin["user"], "plan_other", PWD_USER2)
    now = "2026-12-31T10:00:00+08:00"
    with db.write_conn() as conn:
        conn.execute(
            "INSERT INTO rule_trade_plans(id,user_id,symbol,code,name,strategy_id,strategy_name,plan_json,status,note,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            ("plan-own", trading.user["user"]["id"], "sh600000", "600000", "浦发银行", "v2_breakout", "测试策略", json.dumps({"buy_cn": "回踩买入", "stop_pct": 5}), "planned", "own", now, now),
        )
        conn.execute(
            "INSERT INTO rule_trade_plans(id,user_id,symbol,code,name,strategy_id,strategy_name,plan_json,status,note,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            ("plan-other", other["user"]["id"], "sz000001", "000001", "平安银行", "v2_breakout", "测试策略", "{}", "planned", "other", now, now),
        )
    resp = client.get("/api/bridge/v1/signals/latest", headers=trading.trade_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [p["id"] for p in body["plans"]] == ["plan-own"]
    assert body["plans"][0]["plan"]["stop_pct"] == 5 and body["plans"][0]["status"] == "planned"
    assert "不构成投资建议" in body["disclaimer"] and "不会自动下单" in body["disclaimer"]
    assert "plan-other" not in resp.text


def test_high_board_research_feed_is_read_only(trading):
    client = trading.client
    before = _orders_count()
    resp = client.get("/api/bridge/v1/research/high-board", headers=trading.trade_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True and body["status"] == "paper_only" and body["auto_order"] is False
    assert body["scope"] == "research_only_public_high_board"
    assert "不会自动下单" in body["disclaimer"]
    hb = body["high_board"]
    assert hb["version"] and hb["auto_order"] is False and isinstance(hb["plans"], list)
    assert hb["paper"]["kind"] == "event_level_forward_paper"
    assert hb["evidence"]["portfolio_10w"]["oos_net_pct"] == 82.71
    # Polling a research feed must never create an order.
    assert _orders_count() == before
    assert client.post("/api/bridge/v1/research/high-board", headers=trading.trade_headers).status_code == 405


def test_bridge_v1_uses_api_key_not_shared_access_token(trading, monkeypatch):
    client = trading.client
    monkeypatch.setenv("QUANTDESK_ACCESS_TOKEN", "shared-secret-for-test")
    # External bridge v1 is protected by its own API key and remains reachable.
    assert client.get("/api/bridge/v1/accounts", headers=trading.trade_headers).status_code == 200
    # Management routes still require both the shared access token and the login session.
    assert client.get("/api/bridge/status", headers=trading.user_headers).status_code == 401
    with_token = client.get("/api/bridge/status", headers={**trading.user_headers, "X-QuantDesk-Token": "shared-secret-for-test"})
    assert with_token.status_code == 200, with_token.text


def test_probe_routes_read_only_ownership_and_sanitisation(trading, monkeypatch):
    client = trading.client
    aid = trading.account_id
    other = _create_user(trading.admin["user"], "probe_other", PWD_USER2)
    other_headers = _bearer(other["token"])
    calls: list[str] = []

    def fake_probe(account_id: str, *, timeout: float = 8.0, include_orders: bool = True) -> dict:
        calls.append(account_id)
        return {
            "ok": False,
            "read_only": True,
            "orders_sent": 0,
            "cancels_sent": 0,
            "xtquant": {"installed": True, "version": "250807.1.2", "import_ok": True},
            "stage": "connect",
            "connected": False,
            "subscribed": False,
            "asset_ok": False,
            "asset": None,
            "positions_count": None,
            "orders_count": None,
            "trades_count": None,
            "latency_ms": 3100.0,
            "timed_out": False,
            "error": {"type": "QmtError", "message": "QMT 终端连接失败（返回码 -1）；userdata_mini D:\\Secret\\12345678\\userdata_mini；key qdb_secretvalue", "stage": "connect"},
            "account_id": account_id,
            "account_no_masked": "****5678",
        }

    monkeypatch.setattr(broker_service, "probe_qmt_account", fake_probe)
    probe = client.post(f"/api/bridge/accounts/{aid}/probe", headers=trading.user_headers)
    assert probe.status_code == 200, probe.text
    body = probe.json()
    assert body["ok"] is False and body["read_only"] is True and body["orders_sent"] == 0 and body["cancels_sent"] == 0
    assert body["account_no_masked"] == "****5678" and body["probe"]["stage"] == "connect"
    assert "12345678" not in probe.text and "D:\\Secret" not in probe.text and "qdb_secretvalue" not in probe.text
    assert "<path>" in probe.text and "qdb_***" in probe.text
    assert calls == [aid]

    # Admin can probe the same qmt_real account; non-admin cannot use the admin endpoint.
    admin_probe = client.post(f"/api/admin/bridge/accounts/{aid}/probe", headers=trading.admin_headers)
    assert admin_probe.status_code == 200, admin_probe.text
    assert client.post(f"/api/admin/bridge/accounts/{aid}/probe", headers=trading.user_headers).status_code == 403
    # Another user cannot probe an account bound to the trading user.
    other_probe = client.post(f"/api/bridge/accounts/{aid}/probe", headers=other_headers)
    _assert_error(other_probe, 403, "account_not_owned")
    # A non-qmt_real account cannot be probed.
    manual = acct.create_account({"name": "人工账本", "account_type": "manual_live", "broker": "测试券商", "account_no": "22334455", "initial_cash": 10000})
    admin_manual = client.post(f"/api/admin/bridge/accounts/{manual['id']}/probe", headers=trading.admin_headers)
    _assert_error(admin_manual, 400, "account_type_not_allowed")

    status = client.get("/api/bridge/status", headers=trading.user_headers)
    assert status.status_code == 200
    st = status.json()
    assert st["qmt_probe_endpoint"] == "/api/bridge/accounts/{account_id}/probe"
    assert {"installed", "version", "import_ok", "import_error", "terminal_detected", "ready_for_connection"} <= set(st["qmt_runtime"])
    assert "detected_paths" not in st["qmt_runtime"] and "qmt_path" not in st["qmt_runtime"]
    overview = client.get("/api/admin/bridge/overview", headers=trading.admin_headers)
    assert overview.status_code == 200 and overview.json()["qmt_probe_endpoint"] == "/api/admin/bridge/accounts/{account_id}/probe"


def test_real_qmt_adapter_through_open_bridge_fails_closed(trading, monkeypatch):
    """Use the real QmtClient (not FakeQmtClient) end-to-end through open_bridge/broker_service."""

    client = trading.client
    aid = trading.account_id
    monkeypatch.setattr(broker_service, "QmtClient", QmtClient)
    assert trading.fake_state["submitted"] == []
    body = _order_body(aid, client_order_id="real-no-terminal")
    resp = client.post("/api/bridge/v1/orders", headers=trading.trade_headers, json=body)
    err = _assert_error(resp, 503, "qmt_unavailable")
    details = err["error"]["details"]
    assert details["status"] == "failed" and details["retryable"] is False and details["may_have_reached_broker"] is False
    assert details["order_id"] and details["client_order_id"] == "real-no-terminal"
    assert "12345678" not in resp.text and str(trading.qmt_dir) not in resp.text and trading.trade_key["api_key"] not in resp.text
    with db.read_conn() as conn:
        orders = conn.execute("SELECT * FROM orders WHERE account_id=?", (aid,)).fetchall()
        fills = conn.execute("SELECT COUNT(*) FROM fills").fetchone()[0]
        positions = conn.execute("SELECT COUNT(*) FROM broker_positions").fetchone()[0]
        idem = conn.execute("SELECT * FROM bridge_idempotency WHERE client_order_id='real-no-terminal'").fetchone()
    assert len(orders) == 1 and orders[0]["status"] == "failed" and orders[0]["broker_order_id"] is None and orders[0]["filled_shares"] == 0
    assert fills == 0 and positions == 0
    assert idem["status"] == "failed" and idem["http_status"] == 503 and idem["error_code"] == "qmt_unavailable"
    # Replaying the same client_order_id returns the stored failure; it never reconnects/orders.
    replay = client.post("/api/bridge/v1/orders", headers=trading.trade_headers, json=body)
    replay_err = _assert_error(replay, 503, "qmt_unavailable")
    assert replay.json()["idempotent_replay"] is True and replay_err["error"]["details"]["order_id"] == details["order_id"]
    with db.read_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders WHERE account_id=?", (aid,)).fetchone()[0] == 1
    assert trading.fake_state["submitted"] == []


def test_real_qmt_probe_endpoint_reports_truthful_failure(trading):
    """Probe route with the real QmtClient/probe (no monkeypatched probe) against empty userdata."""

    client = trading.client
    resp = client.post(f"/api/bridge/accounts/{trading.account_id}/probe", headers=trading.user_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is False and body["read_only"] is True
    assert body["orders_sent"] == 0 and body["cancels_sent"] == 0
    assert body["account_no_masked"] == "****5678"
    probe = body["probe"]
    assert probe["ok"] is False and probe["connected"] is False and probe["subscribed"] is False
    assert probe["orders_sent"] == 0 and probe["cancels_sent"] == 0
    assert probe["stage"] in {"check_xtquant", "check_path", "load_xtquant", "create_trader", "start", "connect", "subscribe", "timeout"}
    assert probe["error"] and probe["error"]["message"]
    for secret in ("12345678", str(trading.qmt_dir), trading.trade_key["api_key"]):
        assert secret not in resp.text
    with db.read_conn() as conn:
        # A read-only probe never writes orders/fills/broker mirror tables.
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM fills").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM broker_orders").fetchone()[0] == 0
