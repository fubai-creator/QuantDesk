"""V3.9 regression tests: auto-refresh staleness policy, lightweight market APIs, and stable
device sessions (same browser/APK replaces its own login slot; legacy same-UA session replaced)."""
from __future__ import annotations

import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from quantdesk import auth, db
from quantdesk.service import _market_stale

CN = timezone(timedelta(hours=8))


def _at(y, mo, d, h, mi, s=0):
    return datetime(y, mo, d, h, mi, s, tzinfo=CN)


def test_market_stale_policy_trading_close_and_weekend():
    # Trading session (Mon 2026-12-28 10:00): stale only after 90 seconds.
    now = _at(2026, 12, 28, 10, 0, 0)
    assert _market_stale({"fetched_at": _at(2026, 12, 28, 9, 58, 29).isoformat()}, now) is True
    assert _market_stale({"fetched_at": _at(2026, 12, 28, 9, 58, 40).isoformat()}, now) is False
    # After the close (15:30): stale if snapshot predates today's 15:05 close, fresh afterwards.
    now = _at(2026, 12, 28, 15, 30, 0)
    assert _market_stale({"fetched_at": _at(2026, 12, 28, 14, 59, 0).isoformat()}, now) is True
    assert _market_stale({"fetched_at": _at(2026, 12, 28, 15, 6, 0).isoformat()}, now) is False
    assert _market_stale({"fetched_at": _at(2026, 12, 28, 17, 13, 0).isoformat()}, now) is False
    # Before the open: keep yesterday's close snapshot.
    now = _at(2026, 12, 29, 8, 0, 0)
    assert _market_stale({"fetched_at": _at(2026, 12, 28, 17, 13, 0).isoformat()}, now) is False
    # Weekend: keep the last close unless the cache is > 3 days old.
    now = _at(2027, 1, 2, 12, 0, 0)  # Saturday
    assert _market_stale({"fetched_at": _at(2026, 12, 31, 15, 10, 0).isoformat()}, now) is False
    assert _market_stale({"fetched_at": _at(2026, 12, 28, 15, 10, 0).isoformat()}, now) is True
    # Missing/broken timestamp is treated as stale.
    assert _market_stale({}, now) is True
    assert _market_stale({"fetched_at": "not-a-date"}, now) is True


def test_schema13_device_id_column_and_old_db_migration(tmp_path, monkeypatch):
    legacy = tmp_path / "schema11.db"
    monkeypatch.setattr(db, "DB_PATH", legacy)
    db.init_db()
    with db.read_conn() as conn:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(user_sessions)").fetchall()}
        assert "device_id" in cols
        assert db.db_stats()["schema_version"] == db.SCHEMA_VERSION >= 13
    # Simulate an old (schema 11) user_sessions table without device_id, then migrate.
    raw = sqlite3.connect(str(legacy))
    try:
        raw.execute("DROP INDEX IF EXISTS idx_user_sessions_device")
        raw.execute("ALTER TABLE user_sessions DROP COLUMN device_id")
        raw.execute("DELETE FROM schema_migrations WHERE version>=12")
        raw.commit()
    finally:
        raw.close()
    db.init_db()
    with db.read_conn() as conn:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(user_sessions)").fetchall()}
        versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
    assert "device_id" in cols and db.SCHEMA_VERSION in versions


def test_device_sessions_replace_same_device_and_legacy_ua(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "device_sessions.db")
    db.init_db()
    auth.set_system_setting("max_sessions_per_user", "2")
    user, _ = auth.register_user("device_user", "Device-Test-2026!")
    uid = user["id"]
    # Legacy login (pre-V3.9 client: no device_id), same UA as the upgraded browser.
    t_legacy, _ = auth.create_session(uid, user_agent="Mozilla/5.0 TestBrowser", ip="1.1.1.1")
    assert auth.count_active_sessions(uid) == 1
    # First login from the upgraded browser with a device_id must replace the legacy same-UA session.
    t1, s1 = auth.create_session(uid, user_agent="Mozilla/5.0 TestBrowser", ip="1.1.1.1", device_id="dev-aaaa-1111")
    assert s1["device_id"] == "dev-aaaa-1111"
    assert auth.count_active_sessions(uid) == 1
    assert auth.get_session_user(t_legacy) is None  # old tab's token was revoked
    assert auth.get_session_user(t1) is not None
    # Logging in again from the same browser/APK (new tab, re-login) replaces its own session only.
    t1b, _ = auth.create_session(uid, user_agent="Mozilla/5.0 TestBrowser", ip="1.1.1.1", device_id="dev-aaaa-1111")
    assert auth.count_active_sessions(uid) == 1
    assert auth.get_session_user(t1) is None and auth.get_session_user(t1b) is not None
    # A second distinct device uses the second slot; its UA is different and must not be replaced.
    t2, _ = auth.create_session(uid, user_agent="Mozilla/5.0 OtherPhone", ip="2.2.2.2", device_id="dev-bbbb-2222")
    assert auth.count_active_sessions(uid) == 2
    assert auth.get_session_user(t2) is not None
    # A third distinct device exceeds the configured limit of 2.
    with pytest.raises(auth.AuthConflictError):
        auth.create_session(uid, user_agent="Mozilla/5.0 ThirdPhone", ip="3.3.3.3", device_id="dev-cccc-3333")
    assert auth.count_active_sessions(uid) == 2
    # Re-login on the first device still works at the limit (replacement happens before counting).
    t1c, _ = auth.create_session(uid, user_agent="Mozilla/5.0 TestBrowser", ip="1.1.1.1", device_id="dev-aaaa-1111")
    assert auth.get_session_user(t1c) is not None and auth.get_session_user(t2) is not None
    # Sessions list exposes device ids for the "我的登录设备" view.
    sessions = auth.list_own_sessions(uid)
    ids = {s["device_id"] for s in sessions if s.get("active")}
    assert {"dev-aaaa-1111", "dev-bbbb-2222"} <= ids


def test_market_lite_and_meta_endpoints(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from quantdesk.main import app

    monkeypatch.setenv("QUANTDESK_AUTO_REFRESH", "0")  # never hit external data sources in tests
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "market_lite.db")
    db.init_db()
    admin, _ = auth.register_user("lite_admin", "Lite-Test-2026!")
    token, _ = auth.create_session(admin["id"], user_agent="pytest", device_id="pytest-device-1")
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        assert client.get("/api/market/meta").status_code == 401
        assert client.get("/api/market?lite=1").status_code == 401
        r = client.get("/api/market?lite=1", headers=headers)
        assert r.status_code == 200, r.text[:300]
        lite = r.json()
        assert lite["meta"]["universe_omitted"] is True and lite["universe"] == []
        assert len(lite["advanced"]) == 60 and "short_term" in lite
        # Lightweight freshness probe: tiny, authenticated, matches the snapshot timestamp.
        head_r = client.get("/api/market/meta", headers=headers)
        assert head_r.status_code == 200
        head = head_r.json()
        assert head["meta"]["fetched_at"] == lite["meta"]["fetched_at"]
        assert "refreshing" in head and "market_status" in head
        assert len(r.content) > 10 * len(head_r.content)  # lite payload is still far larger than the probe
        # V3.9.6 compact universe: array-encoded, authenticated, much smaller than the legacy full payload.
        assert client.get("/api/market/universe").status_code == 401
        uni_r = client.get("/api/market/universe", headers=headers)
        assert uni_r.status_code == 200
        uni = uni_r.json()
        assert uni["schema"] == "v396-universe-array"
        assert isinstance(uni["rows"], list) and len(uni["rows"]) > 5_000 and isinstance(uni["rows"][0], list)
        assert "symbol" in uni["fields"] and "final_score" in uni["fields"] and "main_net_rate_pct" in uni["fields"]
        assert len(uni_r.content) < len(r.content) + 200_000  # compact pool is not a hidden 6MB payload
        # V3.9.6: new auth-only forward-check endpoint; PWA service worker served at root with scope /.
        assert client.get("/api/signals/review").status_code == 401
        sw = client.get("/sw.js")
        assert sw.status_code == 200
        assert sw.headers.get("service-worker-allowed") == "/"
        assert "no-cache" in sw.headers.get("cache-control", "")
        assert "quantdesk-shell-v3.13.0" in sw.text
        # Full payload (used in background / on data change) fills the universe and clears the flag.
        full = client.get("/api/market", headers=headers).json()
        assert full["meta"]["universe_omitted"] is False
        assert len(full["universe"]) == full["meta"]["universe_count"]
        assert len(full["universe"]) > 5_000


def test_maybe_auto_refresh_spawns_background_refresh(monkeypatch):
    from quantdesk import service as service_module
    from quantdesk.service import QuantService

    monkeypatch.setenv("QUANTDESK_AUTO_REFRESH", "1")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(service_module, "_market_stale", lambda meta, now=None: True)
    svc = QuantService.__new__(QuantService)
    svc.lock = threading.RLock()
    svc._auto_lock = threading.Lock()
    svc.cache = {"meta": {"fetched_at": "2000-01-01T00:00:00+08:00"}}
    svc.last_error = None
    svc.refresh_count = 0
    svc.last_refresh_finished = 0.0
    svc._auto_refresh_last = 0.0
    svc._refreshing = False
    done = threading.Event()
    called = []

    def fake_refresh(*, force=False):
        called.append(force)
        done.set()
        return svc.cache

    monkeypatch.setattr(svc, "refresh", fake_refresh)
    assert svc.maybe_auto_refresh() is True
    assert done.wait(2.0) is True and called == [True]
    time.sleep(0.05)
    assert svc.is_refreshing() is False
    # Environment switch disables automatic refreshes entirely (used by tests / offline mode).
    monkeypatch.setenv("QUANTDESK_AUTO_REFRESH", "0")
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "synthetic")
    assert svc.maybe_auto_refresh() is False
