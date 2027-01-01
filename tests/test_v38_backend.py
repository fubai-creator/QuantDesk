"""V3.8 backend regression tests: schema 11, None-safe refresh, overheat/action score,
short-term watchlists, rule trade plans, strategy-engine fields and 1–3 day helpers.

Contract: ``build/v38_contract.md`` (QuantDesk 3.8.0, SQLite schema 11).

Isolation
---------
* Every test uses a private ``tmp_path`` SQLite DB + temp data dirs (QUANTDESK_DATA_DIR and
  module-level config/service/market paths redirected), never real ``data/quant``.
* The API is driven with ``TestClient``; background workers are no-ops, refresh/network
  dependencies are stubbed/booby-trapped.
* The refresh test stubs snapshot/fund/index/sentiment/K-line/deep-enrichment calls with
  synthetic data — no network. Trade API tests use a synthetic ``_payload``.
* No sleeps; clocks used for short_term are frozen.
"""

from __future__ import annotations

import json
import math
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from quantdesk import __version__
from quantdesk import auth
from quantdesk import config as config_module
from quantdesk import db
from quantdesk import deep as deep_engine
from quantdesk import funds as fund_engine
from quantdesk import main as main_module
from quantdesk import market as market_module
from quantdesk import service as service_module
from quantdesk import short_term
from quantdesk import short_term as short_term_engine
from quantdesk import simulation as simulation_module
from quantdesk import strategy_lab
from quantdesk import trade_rules
from quantdesk.config import DEFAULT_SETTINGS
from quantdesk.factors import compute_technicals, extract_history
from quantdesk.service import (
    QuantService,
    _apply_overheat_fields,
    _block_reasons,
    _chip_overhang_risk,
    _fmt_num,
    _overheat_level,
    _overheat_risk,
    _strategy_reasons,
    clean_settings,
)

SHANGHAI = timezone(timedelta(hours=8))
PWD = "V38!TestPass#2026"
PWD2 = "V38!SecondPass#2027"

EXPECTED_SCHEMA = 14
EXPECTED_MIN_VERSION = (3, 8, 0)


def _version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in str(version).split(".") if part.isdigit())


# ---------------------------------------------------------------------------
# Fixtures / small helpers
# ---------------------------------------------------------------------------
def _llm_stub() -> dict:
    return {"provider": "test", "model": "stub-model", "model_display": "Stub Model", "connected": False}


@pytest.fixture()
def v38_env(tmp_path, monkeypatch):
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
    monkeypatch.setattr(main_module, "DATA_DIR", data_dir)
    db.init_db()
    return SimpleNamespace(
        tmp_path=tmp_path,
        data_dir=data_dir,
        history_dir=history_dir,
        db_path=db_path,
        settings_path=paths["SETTINGS_PATH"],
        market_cache=paths["MARKET_CACHE_PATH"],
    )


def _noop_worker(stop_event) -> None:  # noqa: ARG001
    return None


@pytest.fixture()
def v38_api_env(v38_env, monkeypatch):
    monkeypatch.setattr(
        main_module,
        "network_info",
        lambda: {
            "bind_host": "127.0.0.1",
            "port": 8765,
            "lan_enabled": False,
            "local_url": "http://127.0.0.1:8765",
            "lan_urls": [],
            "public_url": None,
            "auth_required": False,
            "tunnel": None,
            "notice": "unit-test stub",
        },
    )
    monkeypatch.setattr(main_module, "llm_status", _llm_stub)
    monkeypatch.setattr(main_module, "_bg_worker", _noop_worker)
    monkeypatch.setattr(main_module, "_automation_worker", _noop_worker)
    monkeypatch.setattr(main_module, "_sim_review_worker", _noop_worker)

    def _forbidden_refresh(self, *, force: bool = False):  # noqa: ARG001
        raise AssertionError("QuantService.refresh must not be called by V3.8 API tests")

    def _forbidden_market_load():
        raise AssertionError("simulation._features_for_simulation must not be called by V3.8 API tests")

    monkeypatch.setattr(service_module.QuantService, "refresh", _forbidden_refresh)
    monkeypatch.setattr(simulation_module, "_features_for_simulation", _forbidden_market_load)
    monkeypatch.setattr(service_module, "_SERVICE", None)
    monkeypatch.delenv("QUANTDESK_ACCESS_TOKEN", raising=False)
    main_module._AUTH_THROTTLE.clear()
    with TestClient(main_module.app) as client:
        yield SimpleNamespace(client=client, env=v38_env)
    main_module._AUTH_THROTTLE.clear()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _request(client: TestClient, method: str, path: str, headers: dict | None = None, payload: dict | None = None):
    kwargs: dict = {"headers": headers or {}}
    if payload is not None:
        kwargs["json"] = payload
    return client.request(method, path, **kwargs)


def _register_api(client: TestClient, username: str, password: str = PWD, display_name: str | None = None):
    payload: dict = {"username": username, "password": password}
    if display_name is not None:
        payload["display_name"] = display_name
    resp = client.post("/api/auth/register", json=payload)
    assert resp.status_code == 200, f"register {username!r} failed: {resp.status_code} {resp.text}"
    data = resp.json()
    return data["user"], data["token"]


def _login_api(client: TestClient, username: str, password: str = PWD):
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, f"login {username!r} failed: {resp.status_code} {resp.text}"
    data = resp.json()
    return data["user"], data["token"]


def _count(sql: str, params: tuple = ()) -> int:
    with db.read_conn() as conn:
        return int(conn.execute(sql, params).fetchone()[0])


# ---------------------------------------------------------------------------
# Schema 11 fixtures
# ---------------------------------------------------------------------------
SCHEMA10_STUB_SQL = """
CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);
INSERT INTO schema_migrations(version, applied_at) VALUES (10, '2026-12-20T10:00:00+08:00');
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
    created_by TEXT,
    super_admin INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX idx_users_username_lower ON users(lower(username));
CREATE TABLE system_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
INSERT INTO users(id,username,display_name,password_hash,role,status,created_at,updated_at,last_login_at,created_by,super_admin)
VALUES ('usr_legacy_admin','legacyadmin','Legacy Admin','pbkdf2_sha256$1$00$00','admin','active','2026-01-01T08:00:00+08:00','2026-01-01T08:00:00+08:00',NULL,NULL,1);
"""


# ---------------------------------------------------------------------------
# Synthetic K-line / market-row builders
# ---------------------------------------------------------------------------
def _kline_rows(n: int = 80, *, start: date = date(2026, 8, 3)) -> list[list]:
    """Mildly oscillating uptrend: RSI ~63, extension ~3%, enough bars for compute_technicals."""

    rows: list[list] = []
    day = start
    while len(rows) < n:
        if day.weekday() < 5:
            i = len(rows)
            close = 10.0 + 0.02 * i + 0.45 * math.sin(i / 2.5)
            rows.append(
                [
                    day.isoformat(),
                    round(close - 0.03, 3),
                    round(close, 3),
                    round(close + 0.12, 3),
                    round(close - 0.12, 3),
                    float(1_000_000 + i * 1_000),
                ]
            )
        day += timedelta(days=1)
    return rows


def _market_row(code: str, name: str, **overrides) -> dict:
    base = {
        "code": code, "name": name, "stock_type": "GP-A", "state": "",
        "zxj": 10.0, "zd": 0.0, "zdf": 0.0, "hsl": 4.0, "lb": 1.5,
        "zdf_d5": 2.0, "zdf_d10": 4.0, "zdf_d20": 8.0, "zdf_d60": 12.0,
        "zdf_w52": 15.0, "zdf_y": 10.0, "zf": 4.0, "zljlr": 1000.0,
        "zllr": 5000.0, "zllc": 4000.0, "zllr_d5": 14000.0, "zllc_d5": 10000.0,
        "turnover": 50000.0, "volume": 200000.0, "pe_ttm": 20.0, "pn": 2.0,
        "zsz": 200.0, "ltsz": 150.0, "speed": 0.0,
    }
    base.update(overrides)
    return base


def _snapshot_row(code: str, name: str, **overrides) -> dict:
    """Row for short_term.build_short_term's snapshot frame (already-prepared columns)."""

    base = {
        "code": code, "name": name, "is_active": True, "is_st": False, "is_new": False,
        "zxj": 12.0, "float_cap_yi": 200.0, "turnover_yi": 8.0, "limit_down": False, "limit_up": False,
        "main_net_rate_pct": 5.0, "main_net_wan": 8000.0, "main_net_5d_rate_pct": 3.0, "main_net_5d_wan": 12000.0,
        "zdf": 3.0, "zdf_d5": 8.0, "zdf_d10": 10.0, "zdf_d20": 8.0, "lb": 2.0, "hsl": 6.0,
    }
    base.update(overrides)
    return base


def _short_term_universe():
    """Snapshot + histories + sentiment covering momentum filters, risk flags and the limit-up pool."""

    rows = [
        # limit-up observation rows (must never appear in momentum)
        _snapshot_row("sh600868", "梅雁吉祥", limit_up=True, zdf=10.0, zdf_d5=20.0, zdf_d20=15.0, zxj=5.2, float_cap_yi=80.0, turnover_yi=12.0, lb=2.0, hsl=25.0, main_net_rate_pct=8.0, main_net_wan=9000.0, main_net_5d_rate_pct=5.0, main_net_5d_wan=15000.0),
        _snapshot_row("sh600000", "浦发银行", limit_up=True, zdf=10.0, zdf_d5=6.0, zxj=9.0, float_cap_yi=100.0, turnover_yi=9.0, hsl=10.0, main_net_rate_pct=4.0, main_net_wan=7000.0),
        _snapshot_row("sz000001", "平安银行", limit_up=True, zdf=10.0, zdf_d5=5.0, zxj=12.0, float_cap_yi=200.0, turnover_yi=8.0, hsl=8.0, main_net_rate_pct=2.0, main_net_wan=4000.0),
        # clean momentum candidate
        _snapshot_row("sz000010", "资金强势A", zdf=3.0, zdf_d5=8.0, zdf_d20=8.0, lb=2.0, hsl=6.0, main_net_rate_pct=5.0, main_net_wan=8000.0, main_net_5d_rate_pct=3.0, main_net_5d_wan=12000.0),
        # risky but still included (soft penalties / risk_flags)
        _snapshot_row("sz000011", "资金强势B", zdf=7.2, zdf_d5=22.0, zdf_d10=25.0, zdf_d20=30.0, lb=7.0, hsl=25.0, main_net_rate_pct=3.5, main_net_wan=5000.0, main_net_5d_rate_pct=-1.0, main_net_5d_wan=-500.0, zxj=15.0, float_cap_yi=80.0, turnover_yi=6.0),
        # excluded rows
        _snapshot_row("sz000012", "极端过热", limit_down=False, zdf=9.0, zdf_d5=40.0, lb=3.0, hsl=8.0, main_net_rate_pct=6.0, main_net_wan=9000.0),
        _snapshot_row("sz000013", "ST样本", is_st=True, zdf=3.0, lb=2.0, hsl=6.0, main_net_rate_pct=6.0),
        _snapshot_row("sz000014", "新股样本", is_new=True, zdf=3.0, lb=2.0, hsl=6.0, main_net_rate_pct=6.0),
        _snapshot_row("sz000015", "低价样本", zxj=1.8, zdf=3.0, lb=2.0, hsl=6.0, main_net_rate_pct=6.0),
        _snapshot_row("sz000016", "小市值样本", float_cap_yi=10.0, zdf=3.0, lb=2.0, hsl=6.0, main_net_rate_pct=6.0),
        _snapshot_row("sz000017", "低成交样本", turnover_yi=1.0, zdf=3.0, lb=2.0, hsl=6.0, main_net_rate_pct=6.0),
        _snapshot_row("sz000018", "无历史样本", zdf=3.0, zdf_d5=8.0, lb=2.0, hsl=6.0, main_net_rate_pct=6.0),
    ]
    df = pd.DataFrame(rows)
    hist_rows = _kline_rows(80)
    histories = {
        "sz000010": extract_history(hist_rows),
        "sz000011": extract_history(hist_rows),
    }
    sentiment = {
        "available": True,
        "limit_up_pool": 3,
        "broken_board_pool": 5,
        "broken_rate_pct": 10.5,
        "max_boards": 4,
        "prev_limit_up_count": 24,
        "prev_limit_up_avg_chg_pct": 0.72,
        "prev_limit_up_up_ratio_pct": 45.8,
        "prev_limit_up_again_limit": 4,
        "boards_distribution": {"1": 37, "2": 3, "3": 1},
        "source": "unit-test-zt-pool",
        "limit_up_rows": [
            {"code": "600868", "symbol": "sh600868", "name": "梅雁吉祥", "price": 5.2, "change_pct": 10.0, "boards": 4, "seal_wan": 5000.0, "broken": 2, "turnover_rate": 25.0, "industry": "电力", "amount_yi": 12.0, "float_cap_yi": 80.0, "first_seal": "09:35"},
            {"code": "600000", "symbol": "sh600000", "name": "浦发银行", "price": 9.0, "change_pct": 10.0, "boards": 2, "seal_wan": 9000.0, "broken": 0, "turnover_rate": 10.0, "industry": "银行", "amount_yi": 9.0, "float_cap_yi": 100.0, "first_seal": "09:40"},
            {"code": "000001", "symbol": "sz000001", "name": "平安银行", "price": 12.0, "change_pct": 10.0, "boards": 1, "seal_wan": 2000.0, "broken": 0, "turnover_rate": 8.0, "industry": "银行", "amount_yi": 8.0, "float_cap_yi": 200.0, "first_seal": "10:00"},
        ],
    }
    return df, histories, sentiment


# ===========================================================================
# 1. Schema 11: rule_trade_plans table/index + migration from schema 10
# ===========================================================================
def test_fresh_schema11_has_rule_trade_plans_table_index_and_defaults(v38_env):
    assert _version_tuple(__version__) >= EXPECTED_MIN_VERSION
    assert db.SCHEMA_VERSION >= EXPECTED_SCHEMA
    with db.read_conn() as conn:
        versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
        tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        columns = {r["name"]: dict(r) for r in conn.execute("PRAGMA table_info(rule_trade_plans)").fetchall()}
        indexes = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='rule_trade_plans'").fetchall()}
        table_sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='rule_trade_plans'").fetchone()["sql"]
    assert EXPECTED_SCHEMA in versions and db.SCHEMA_VERSION in versions
    assert "rule_trade_plans" in tables
    assert set(columns) == {"id", "user_id", "symbol", "code", "name", "strategy_id", "strategy_name", "plan_json", "status", "note", "created_at", "updated_at"}
    assert columns["user_id"]["notnull"] == 1 and columns["symbol"]["notnull"] == 1
    assert columns["plan_json"]["dflt_value"] == "'{}'" and columns["status"]["dflt_value"] == "'planned'"
    assert "idx_rule_trade_plans_user" in indexes
    for status in ("planned", "armed", "triggered", "canceled", "expired"):
        assert status in table_sql
    # Required fields for the per-user index: user_id + created_at.
    with db.read_conn() as conn:
        index_cols = {r["name"] for r in conn.execute("PRAGMA index_info(idx_rule_trade_plans_user)").fetchall()}
    assert {"user_id", "created_at"} <= index_cols
    assert db.db_stats()["schema_version"] == db.SCHEMA_VERSION >= EXPECTED_SCHEMA

    now = "2026-12-28T10:00:00+08:00"
    with db.write_conn() as conn:
        conn.execute(
            "INSERT INTO rule_trade_plans(id,user_id,symbol,created_at,updated_at) VALUES (?,?,?,?,?)",
            ("rtp_defaults", "usr_x", "sh600570", now, now),
        )
        row = conn.execute("SELECT * FROM rule_trade_plans WHERE id='rtp_defaults'").fetchone()
    assert row["status"] == "planned" and row["note"] == "" and row["plan_json"] == "{}"
    assert row["code"] == "" and row["name"] == "" and row["strategy_id"] == ""

    # status CHECK constraint is enforced by SQLite.
    with pytest.raises(sqlite3.IntegrityError):
        with db.write_conn() as conn:
            conn.execute(
                "INSERT INTO rule_trade_plans(id,user_id,symbol,status,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                ("rtp_bad", "usr_x", "sh600570", "done", now, now),
            )
    assert _count("SELECT COUNT(*) FROM rule_trade_plans") == 1


def test_schema10_db_migrates_to_11_preserving_data(v38_env, tmp_path, monkeypatch):
    legacy_db = tmp_path / "legacy_schema10.db"
    conn = sqlite3.connect(str(legacy_db))
    try:
        conn.executescript(SCHEMA10_STUB_SQL)
        conn.commit()
        old_tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        conn.close()
    assert "rule_trade_plans" not in old_tables, "fixture must start from a genuine schema-v10 DB"

    monkeypatch.setattr(db, "DB_PATH", legacy_db)
    db.init_db()

    with db.read_conn() as conn:
        tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
        legacy_user = conn.execute("SELECT id, username, role, super_admin FROM users WHERE id='usr_legacy_admin'").fetchone()
        indexes = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='rule_trade_plans'").fetchall()}
    assert "rule_trade_plans" in tables and "idx_rule_trade_plans_user" in indexes
    assert versions == [10, db.SCHEMA_VERSION] and db.SCHEMA_VERSION >= EXPECTED_SCHEMA
    assert legacy_user["username"] == "legacyadmin" and legacy_user["role"] == "admin" and legacy_user["super_admin"] == 1
    assert _count("SELECT COUNT(*) FROM rule_trade_plans") == 0

    # Idempotent and usable after upgrade (per-user rows can be inserted with the new schema).
    db.init_db()
    with db.write_conn() as conn:
        conn.execute(
            "INSERT INTO rule_trade_plans(id,user_id,symbol,code,name,strategy_id,strategy_name,plan_json,status,note,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            ("rtp_after_upgrade", "usr_legacy_admin", "sh600570", "600570", "恒生电子", "v2_breakout_trail", "策略", "{}", "planned", "", "2026-12-28T10:00:00+08:00", "2026-12-28T10:00:00+08:00"),
        )
    assert _count("SELECT COUNT(*) FROM rule_trade_plans WHERE user_id='usr_legacy_admin'") == 1
    assert _count("SELECT COUNT(*) FROM schema_migrations WHERE version=?", (db.SCHEMA_VERSION,)) == 1


# ===========================================================================
# 2. None-safe formatting / overheat risk / action score
# ===========================================================================
def test_fmt_num_and_strategy_reasons_are_none_safe(v38_env):
    assert _fmt_num(None) == "—"
    assert _fmt_num(float("nan")) == "—" and _fmt_num(float("inf")) == "—"
    assert _fmt_num("not-a-number") == "—"
    assert _fmt_num(12.3456) == "12.35" and _fmt_num(12.3, 1) == "12.3"
    assert _fmt_num(5, 2, sign=True) == "+5.00" and _fmt_num(-1.2, 1, sign=True) == "-1.2"
    assert _fmt_num("3.14159", 3) == "3.142"

    # Empty / deeply-missing items never raise.
    assert _strategy_reasons({}) == []
    none_item = {
        "technicals": {"technical_score": None, "rsi14": None, "ma_alignment": "多头排列", "macd_dif": None, "macd_dea": None, "rsi_state": None, "extension_ma20_pct": None, "atr14": None, "atr_pct": None},
        "raw": {"main_net_wan": 5000.0, "main_net_rate_pct": None, "main_net_5d_wan": 12000.0, "zdf_d5": None, "zdf_d20": 12.0, "turnover_yi": 3.5, "volume_ratio": None, "turnover_rate": None},
        "factors": {"volume": 80.0, "flow": 80.0},
        "deep": {
            "order_flow": {"available": False},
            "news": {},
            "chip": {
                "available": True, "main_cost_estimate": None, "main_cost_method": None, "main_cost_premium_pct": None,
                "chip_avg_cost": None, "profit_ratio_pct": None, "concentration90_width_pct": None,
                # V3.8 regression: super_avg_cost present while large_avg_cost is None used to crash
                # with "unsupported format string passed to NoneType.__format__".
                "super_avg_cost": 12.3, "large_avg_cost": None,
                "super_avg_profit_pct": None, "super_avg_pnl_per_share": None, "super_float_pnl_wan": None,
                "large_avg_profit_pct": None, "large_float_pnl_wan": None,
                "main_inflow_outflow_ratio": None, "smart_money_score": None,
                "heatmap": {"available": False},
            },
        },
    }
    reasons = _strategy_reasons(none_item)
    assert isinstance(reasons, list) and len(reasons) >= 6 and all(isinstance(x, str) for x in reasons)
    joined = " ".join(reasons)
    assert "当日主力净流入" in joined and "5日主力累计净流入" in joined
    assert "大单盈利结构" in joined and "大单平均成本 ¥—" in joined and "超大单平均成本 ¥12.30" in joined
    assert "成交额 3.5 亿元" in joined and "量比 —" in joined and "换手 —%" in joined
    assert "主力成本估算 ¥—" in joined and "获利盘 —%" in joined

    # _block_reasons and _overheat_risk must also tolerate missing deep/chip/technical data.
    assert isinstance(_block_reasons(none_item), list)
    assert _overheat_risk({}) == (0.0, [], False)
    assert _overheat_risk({"technicals": {"rsi14": None}, "raw": {"zdf_d5": None}, "deep": {"chip": {"profit_ratio_pct": None, "main_cost_premium_pct": None}}, "change_pct": None}) == (0.0, [], False)
    # Missing chip fields and sub-threshold readings -> no penalty, no TypeError.
    assert _overheat_risk({"technicals": {"rsi14": 66.0}, "raw": {"zdf_d5": 12.0}, "deep": {"chip": {}}, "change_pct": 2.0}) == (0.0, [], False)


def test_contextual_chip_risk_and_momentum_soft_penalty():
    """V3.14: profit ratio / main-cost premium are judged with price position and chip structure.

    Low breakout + locked chips + high paper profit is not treated as a high overhang; an
    extended run with dispersed chips and little bottom support is. Momentum risk remains a
    soft deduction; high RSI/extension/profit are never automatic execution blocks.
    """

    def profile(*, profit, prem, conc, bottom, ext, ret5, ret20, rsi, chg, price_pos, final_score=80.0):
        return {
            "price": 10.0,
            "change_pct": chg,
            "final_score": final_score,
            "technicals": {"rsi14": rsi, "extension_ma20_pct": ext, "technical_score": 85.0, "ma20_slope_5d_pct": 2.0},
            "raw": {"zdf_d5": ret5, "zdf_d20": ret20, "pe_ttm": 30.0, "main_net_wan": 1000.0, "main_net_5d_wan": 2000.0},
            "deep": {"chip": {"available": True, "profit_ratio_pct": profit, "main_cost_premium_pct": prem,
                              "concentration90_width_pct": conc, "bottom_chip_pct": bottom,
                              "price_position_pct": price_pos}},
        }

    low = profile(profit=88, prem=12, conc=20, bottom=55, ext=4, ret5=5, ret20=8, rsi=58, chg=2,
                  price_pos=38, final_score=84.0)
    cr = _chip_overhang_risk(low)
    assert cr["available"] is True and cr["level"] == "low"
    assert cr["context"] == "low_locked_high_profit" and "低位高获利" in cr["label"]
    assert cr["flag"] == ""
    low = _apply_overheat_fields(low)
    assert low["risk_flags"] == [] and low["overheat_penalty"] == 0.0 and low["risk_level"] == "normal"
    assert low["action_score"] == 84.0

    high = profile(profit=96, prem=34, conc=58, bottom=10, ext=36, ret5=28, ret20=85, rsi=83, chg=9.6,
                   price_pos=98, final_score=80.0)
    cr = _chip_overhang_risk(high)
    assert cr["level"] == "high" and cr["context"] == "high_overhang" and "高位" in cr["label"]
    high = _apply_overheat_fields(high)
    assert high["overheat_penalty"] == 3.0
    assert high["risk_level"] == "high" and high["position_multiplier"] == 0.5
    assert high["action_score"] == 77.0
    assert high["risk_flags"][0].startswith("短线急涨：")
    assert high["risk_flags"][1].startswith("高位获利回吐风险")
    assert "不是强制禁令" in high["entry_note"] and "硬不追" not in high["entry_note"]
    assert _block_reasons(high) == []  # high price/RSI/profit is risk-scored, not auto-blocked

    moderate = profile(profit=99, prem=14, conc=40, bottom=16, ext=19, ret5=8, ret20=16, rsi=65, chg=4,
                       price_pos=98)
    cr = _chip_overhang_risk(moderate)
    assert cr["level"] == "moderate" and cr["flag"].startswith("获利盘偏重：")
    moderate = _apply_overheat_fields(moderate)
    assert moderate["overheat_penalty"] == 1.0 and moderate["risk_level"] == "watch"
    assert moderate["risk_flags"] and moderate["risk_flags"][0].startswith("获利盘偏重")

    hot_ret5 = {"technicals": {"rsi14": 50.0, "extension_ma20_pct": 5.0}, "raw": {"zdf_d5": 20.0},
                "deep": {"chip": {}}, "change_pct": 2.0, "final_score": 75.0}
    hot_ret5 = _apply_overheat_fields(hot_ret5)
    assert hot_ret5["overheat_penalty"] == 2.0 and hot_ret5["risk_level"] == "high"
    assert hot_ret5["risk_flags"] == ["短线急涨：5日 +20.0%"]

    extreme_rsi = {"technicals": {"rsi14": 80.0, "extension_ma20_pct": 5.0}, "raw": {"zdf_d5": 5.0},
                   "deep": {"chip": {}}, "change_pct": 2.0, "final_score": 75.0}
    extreme_rsi = _apply_overheat_fields(extreme_rsi)
    assert extreme_rsi["overheat_penalty"] == 2.0 and extreme_rsi["risk_level"] == "high"
    assert extreme_rsi["risk_flags"] == ["短线急涨：RSI 80"]

    # Old five raw flags are compacted into one momentum line plus contextual chip risk.
    at_threshold = profile(profit=85, prem=10, conc=30, bottom=30, ext=5, ret5=15, ret20=12, rsi=70, chg=7,
                           price_pos=55)
    at_threshold = _apply_overheat_fields(at_threshold)
    assert at_threshold["risk_flags"] == ["短线急涨：5日 +15.0% / RSI 70 / 今日 +7.0%"]
    assert at_threshold["overheat_penalty"] == 1.0
    assert at_threshold["risk_level"] == "watch"


def test_refresh_applies_overheat_action_score_none_safe_reasons_and_risk_fields(v38_env, monkeypatch):
    """Full ``QuantService.refresh`` with synthetic snapshot/K-line/deep data (no network).

    Verifies the final V3.8 design (research update): hot names get risk_flags/overheat_penalty/
    action_score/risk_level, remain None-safe while building reasons, keep the raw final_score, and
    advanced/final_rank are ordered by action_score. Overheat is a soft penalty only (never a hard
    block); extreme/3+ flag names only get a half-position risk hint.
    """

    from quantdesk import short_term as short_term_module

    raw_df = pd.DataFrame(
        [
            _market_row(
                "sh603383", "顶点软件", zdf=5.13, zdf_d5=17.04, zdf_d10=20.0, zdf_d20=25.0, zdf_d60=35.0,
                zdf_w52=40.0, zdf_y=30.0, lb=2.2, hsl=8.0, zljlr=8000.0, zllr_d5=50000.0, zllc_d5=30000.0,
                turnover=90000.0, pe_ttm=25.0, pn=3.0, zsz=120.0, ltsz=100.0,
            ),
            _market_row(
                "sz000088", "盐田港", zdf=1.2, zdf_d5=3.0, zdf_d10=5.0, zdf_d20=8.0, zdf_d60=10.0,
                zdf_w52=12.0, zdf_y=8.0, lb=1.6, hsl=4.0, zljlr=3000.0, zllr_d5=12000.0, zllc_d5=9000.0,
                turnover=45000.0, pe_ttm=18.0, pn=1.5, zsz=300.0, ltsz=250.0,
            ),
        ]
    )
    fixed_now = datetime(2026, 12, 28, 12, 0, 0, tzinfo=SHANGHAI)
    monkeypatch.setattr(service_module, "now_cn", lambda: fixed_now)
    monkeypatch.setattr(service_module, "iso_now", lambda: fixed_now.isoformat(timespec="seconds"))
    monkeypatch.setattr(short_term_module, "now_cn", lambda: fixed_now)
    monkeypatch.setattr(short_term_module, "market_status", lambda now: {"state": "lunch"})

    monkeypatch.setattr(service_module, "fetch_full_snapshot", lambda: (raw_df, {"fetched_at": fixed_now.isoformat(timespec="seconds"), "source": "synthetic"}))
    monkeypatch.setattr(service_module, "fetch_index_snapshot", lambda: [])
    monkeypatch.setattr(fund_engine, "fetch_fund_universe", lambda: [])
    monkeypatch.setattr(fund_engine, "enrich_fund_items", lambda *args, **kwargs: [])
    monkeypatch.setattr(deep_engine, "get_market_sentiment", lambda trade_date=None: {"available": False})
    monkeypatch.setattr(service_module, "get_kline", lambda symbol, **kwargs: _kline_rows(80))
    monkeypatch.setattr(service_module, "compute_technicals", lambda frame: {"technical_score": 80.0})

    original_serialize = service_module._serialize_position

    def fake_serialize(row, tech):
        item = original_serialize(row, tech)
        sym = str(row["code"])
        common = {"technical_score": 80.0, "atr14": 0.30, "atr_pct": 3.0, "ma_alignment": "多头排列", "ma20_slope_5d_pct": 1.0, "macd_dif": 0.1, "macd_dea": 0.05, "rsi_state": "强势区"}
        if sym == "sh603383":
            item["technicals"].update({**common, "rsi14": 69.9, "extension_ma20_pct": 10.0})
        else:
            item["technicals"].update({**common, "rsi14": 50.0, "extension_ma20_pct": 5.0, "rsi_state": "中性区"})
        return item

    monkeypatch.setattr(service_module, "_serialize_position", fake_serialize)

    def fake_enrich(items, histories, **kwargs):
        for it in items:
            sym = it["symbol"]
            if sym == "sh603383":
                it["deep"] = {
                    "order_flow": {"available": False},
                    "news": {},
                    "data_quality": {},
                    "chip": {
                        "available": True, "profit_ratio_pct": 85.7, "main_cost_premium_pct": 7.37,
                        "main_cost_estimate": None, "main_cost_method": None, "chip_avg_cost": None,
                        "concentration90_width_pct": 25.0, "bottom_chip_pct": 35.0, "price_position_pct": 58.0,
                        "super_avg_cost": 10.5, "large_avg_cost": None,
                        "super_avg_profit_pct": None, "super_avg_pnl_per_share": None, "super_float_pnl_wan": None,
                        "large_avg_profit_pct": None, "large_float_pnl_wan": None,
                        "main_inflow_outflow_ratio": None, "smart_money_score": None,
                        "heatmap": {"available": False},
                    },
                }
            else:
                it["deep"] = {
                    "order_flow": {"available": False},
                    "news": {},
                    "data_quality": {},
                    "chip": {
                        "available": True, "profit_ratio_pct": 60.0, "main_cost_premium_pct": 1.0,
                        "main_cost_estimate": 9.8, "main_cost_method": "test", "chip_avg_cost": 9.5,
                        "concentration90_width_pct": 12.0, "super_avg_cost": None, "large_avg_cost": None,
                        "heatmap": {"available": False},
                    },
                }
        return items

    monkeypatch.setattr(deep_engine, "enrich_shortlist", fake_enrich)
    monkeypatch.setattr(short_term_module, "preselect_symbols", lambda df, limit=50: [])
    monkeypatch.setattr(short_term_module, "build_short_term", lambda df, histories, sentiment, today=None: {"meta": {"model": "stub-short"}, "limit_up": [], "momentum": []})

    svc = QuantService()
    cache = svc.refresh(force=True)
    advanced = {x["symbol"]: x for x in cache["advanced"]}
    assert set(advanced) == {"sh603383", "sz000088"}, [x["symbol"] for x in cache["advanced"]]
    hot, cold = advanced["sh603383"], advanced["sz000088"]

    # Hot (603383-like): 5-day surge + high paper profit, but low/mid position and locked chips;
    # only the momentum line is flagged. Soft penalty 1.0, watch risk, NOT hard-blocked.
    assert hot["overheat_penalty"] == 1.0
    assert hot["risk_flags"] == ["短线急涨：5日 +17.0%"]
    assert hot["chip_risk"]["level"] == "low"
    assert hot["chip_risk"]["context"] == "low_locked_high_profit"
    assert hot["risk_level"] == "watch" and hot["position_multiplier"] == 1.0
    assert hot["execution_ok"] is True and hot["block_reasons"] == []
    assert "短线急涨与筹码结构只做风险提示" in hot["entry_note"] and "不硬性拦截" in hot["entry_note"] and "不是强制禁令" in hot["entry_note"]
    assert hot["final_score"] > hot["action_score"]
    assert hot["action_score"] == round(max(0.0, hot["final_score"] - 1.0), 1)
    assert hot["final_score"] == round(hot["quant_score"] * 0.82 + 80.0 * 0.18, 1)  # raw weighted score untouched

    # Cold: no penalty/flags; normal risk; action_score equals final_score; allowed for planning.
    assert cold["overheat_penalty"] == 0.0 and cold["risk_flags"] == []
    assert cold["risk_level"] == "normal" and cold["position_multiplier"] == 1.0
    assert cold["block_reasons"] == [] and cold["execution_ok"] is True and cold["entry_note"] == ""
    assert cold["action_score"] == cold["final_score"]

    # None-heavy chip (super_avg_cost present, large_avg_cost=None) no longer breaks refresh or reasons.
    assert isinstance(hot["strategy_reasons"], list) and hot["strategy_reasons"]
    hot_reason_text = " ".join(hot["strategy_reasons"])
    assert "大单盈利结构" in hot_reason_text and "大单平均成本 ¥—" in hot_reason_text
    assert isinstance(cold["strategy_reasons"], list)

    # advanced is sorted by action_score desc and final_rank is the 1-based ordinal.
    action_scores = [x["action_score"] for x in cache["advanced"]]
    assert action_scores == sorted(action_scores, reverse=True)
    assert [x["final_rank"] for x in cache["advanced"]] == list(range(1, len(cache["advanced"]) + 1))
    assert cache["short_term"] == {"meta": {"model": "stub-short"}, "limit_up": [], "momentum": []}
    assert cache["limitup_watch"]["model"] == "snapshot_logit_S0"
    assert cache["limitup_watch"]["auto_order"] is False
    assert isinstance(cache["limitup_watch"]["top20"], list)
    assert len(cache["limitup_watch"]["top20"]) <= 20
    # Cache written to the temp path, not the project data dir.
    assert v38_env.market_cache.exists()
    assert json.loads(v38_env.market_cache.read_text(encoding="utf-8"))["short_term"]["meta"]["model"] == "stub-short"
    assert json.loads(v38_env.market_cache.read_text(encoding="utf-8"))["limitup_watch"]["auto_order"] is False


# ===========================================================================
# 3. Market payload: action_score threshold/ranking, short_term + is_super contract
# ===========================================================================
def _adv_item(symbol: str, name: str, price: float, *, final_score: float, action_score: float, penalty: float,
              execution_ok: bool = True, risk_flags: list | None = None, block_reasons: list | None = None) -> dict:
    return {
        "asset_class": "stock", "symbol": symbol, "code": symbol[-6:], "name": name, "board": "主板",
        "price": price, "change": 0.1, "change_pct": 1.5,
        "quant_score": final_score, "technical_score": 80.0, "final_score": final_score,
        "action_score": action_score, "overheat_penalty": penalty, "risk_flags": list(risk_flags or []),
        "execution_ok": execution_ok, "block_reasons": list(block_reasons or []), "strategy_reasons": [],
        "selected_for_action": False, "strategy_status": "watch", "plan": None, "final_rank": 0,
        "factors": {"momentum": 70.0, "trend": 70.0, "volume": 70.0, "flow": 70.0, "volatility": 60.0, "valuation": 60.0},
        "raw": {"pe_ttm": 25.0, "main_net_wan": 5000.0, "main_net_5d_wan": 9000.0, "zdf_d5": 5.0, "zdf_d20": 8.0, "turnover_yi": 4.0, "volume_ratio": 1.6, "turnover_rate": 5.0},
        "technicals": {"technical_score": 80.0, "atr14": round(price * 0.03, 3), "atr_pct": 3.0, "rsi14": 60.0, "extension_ma20_pct": 6.0, "ma20_slope_5d_pct": 1.0, "ma_alignment": "多头排列", "macd_dif": 0.1, "macd_dea": 0.05, "rsi_state": "强势区"},
        "deep": {},
    }


def _short_term_stub() -> dict:
    return {
        "meta": {"model": short_term.SHORT_MODEL_NAME, "trade_date": "2026-12-28", "is_intraday": True, "disclaimer": short_term.SHORT_DISCLAIMER},
        "limit_up": [{"symbol": "sh600868", "code": "600868", "name": "梅雁吉祥", "tag": "高标", "boards": 4, "risk_flags": []}],
        "momentum": [{"symbol": "sz000010", "code": "000010", "name": "资金强势A", "short_score": 88.8, "tags": ["当日主力强流入"], "risk_flags": [], "metrics": {}}],
    }


def _action_market_cache() -> dict:
    """Synthetic cache where final_score order differs from action_score order.

    E=90 final but overheat-blocked (action 78); X=86 final/action 82; Y=84 final/action 84;
    C=82 final but action 79 (< min_score 80); Z=81 final/action 81.
    With min_score=80 and max_positions=2, the action plan must be [Y, X] (not [X, Y] / not containing E or C).
    """

    items = [
        _adv_item("sh600001", "最高综合分被执行拦截", 10.0, final_score=90.0, action_score=78.0, penalty=12.0, execution_ok=False,
                  risk_flags=["5日涨幅 20.0%偏大", "RSI 80偏高"], block_reasons=["技术确认度不足（<60）"]),
        _adv_item("sz000002", "综合高执行低", 10.0, final_score=86.0, action_score=82.0, penalty=4.0, risk_flags=["5日涨幅 15.0%偏大"]),
        _adv_item("sz000003", "执行分最高", 12.0, final_score=84.0, action_score=84.0, penalty=0.0),
        _adv_item("sz000004", "执行分低于门槛", 11.0, final_score=82.0, action_score=79.0, penalty=3.0, risk_flags=["RSI 68偏高"]),
        _adv_item("sz000005", "合格但仓位不够", 9.0, final_score=81.0, action_score=81.0, penalty=0.0),
    ]
    universe = [
        {"asset_class": "stock", "symbol": i["symbol"], "code": i["code"], "name": i["name"], "board": "主板", "price": i["price"], "change_pct": i["change_pct"], "quant_score": i["quant_score"], "eligible": True, "final_score": i["final_score"], "execution_ok": i["execution_ok"], "factors": i["factors"]}
        for i in items
    ]
    universe.append({"asset_class": "fund", "symbol": "sh510300", "code": "510300", "name": "沪深300ETF", "board": "基金", "price": 4.0, "change_pct": 0.4, "quant_score": 70.0, "eligible": True})
    return {
        "schema": 4,
        "version": __version__,
        "meta": {"fetched_at": "2026-12-28T12:00:00+08:00", "source": "synthetic", "next_session": "2026-12-28", "universe_count": 6, "eligible_count": 6, "stock_count": 5, "fund_count": 1, "technical_shortlist": 5, "fund_shortlist": 0, "deep_enriched": 5, "deep_weights": {}, "deep_labels": {}},
        "breadth": {"risk_multiplier": 1.0, "regime_label": "震荡中性", "regime": "neutral", "temperature": 55.0, "advancing": 2800, "declining": 2200, "flat": 100, "advance_ratio": 55.0, "median_change_pct": 0.1, "mean_change_pct": 0.2},
        "indices": [],
        "advanced": items,
        "fund_advanced": [],
        "fund_model": {"name": "test-fund-model"},
        "short_term": _short_term_stub(),
        "universe": universe,
    }


def _action_settings() -> dict:
    return clean_settings({**DEFAULT_SETTINGS, "capital": 100_000.0, "max_positions": 2, "min_score": 80.0})


def _assert_action_payload(payload: dict) -> None:
    # Contract §1.2: action_score/overheat_penalty/risk_flags on advanced; final_score untouched.
    adv = {x["symbol"]: x for x in payload["advanced"]}
    assert set(adv) == {"sh600001", "sz000002", "sz000003", "sz000004", "sz000005"}
    e, x, y, c, z = adv["sh600001"], adv["sz000002"], adv["sz000003"], adv["sz000004"], adv["sz000005"]
    assert (e["final_score"], e["action_score"], e["overheat_penalty"]) == (90.0, 78.0, 12.0)
    assert (x["final_score"], x["action_score"], x["overheat_penalty"]) == (86.0, 82.0, 4.0)
    assert (y["final_score"], y["action_score"], y["overheat_penalty"]) == (84.0, 84.0, 0.0)
    assert (c["final_score"], c["action_score"], c["overheat_penalty"]) == (82.0, 79.0, 3.0)
    assert e["risk_flags"] == ["5日涨幅 20.0%偏大", "RSI 80偏高"] and x["risk_flags"] == ["5日涨幅 15.0%偏大"] and y["risk_flags"] == []
    assert e["execution_ok"] is False and e["selected_for_action"] is False
    # final_score is never overwritten by action_score; every action_score = final_score - penalty.
    for item in adv.values():
        assert item["action_score"] == round(item["final_score"] - item["overheat_penalty"], 1)
        assert "risk_flags" in item and "overheat_penalty" in item

    # Ranking/plan use action_score: Y(84) before X(82), even though X's final_score (86) is higher.
    plan = payload["action_plan"]
    assert [p["symbol"] for p in plan] == ["sz000003", "sz000002"], [(p["symbol"], p["final_score"], p["action_score"]) for p in plan]
    assert [p["selected_for_action"] for p in plan] == [True, True]
    assert [p["strategy_status"] for p in plan] == ["selected", "selected"]
    assert y["selected_for_action"] is True and x["selected_for_action"] is True
    assert plan[0]["plan"] and plan[0]["plan"]["shares"] > 0 and plan[1]["plan"]["shares"] > 0
    # X has the higher raw final_score but is ranked second because its action_score is lower.
    assert plan[0]["final_score"] < plan[1]["final_score"] and plan[0]["action_score"] > plan[1]["action_score"]

    # Threshold + blockers also use action_score/execution_ok, not raw final_score:
    # C: final 82 >= 80 but action 79 < 80 -> below_threshold with an explicit action-score reason.
    assert c["strategy_status"] == "below_threshold" and c["selected_for_action"] is False and c["plan"] is None
    assert any("执行分低于设定门槛 80" in r and "综合分-风险扣分" in r for r in c["block_reasons"]), c["block_reasons"]
    # E: highest final_score, but execution_ok False (hard execution block) -> never planned.
    assert e["strategy_status"] == "watch" and e["plan"] is None
    assert "技术确认度不足（<60）" in e["block_reasons"]
    # Z: action 81 qualifies (plan is pre-computed) but there are only 2 slots -> remains qualified, not selected.
    assert z["strategy_status"] == "qualified" and z["selected_for_action"] is False
    assert z["plan"] is not None and z["plan"]["shares"] > 0
    summary = payload["summary"]
    assert summary["selected_count"] == 2 and summary["qualified_count"] == 3 and summary["watch_count"] == 2

    # short_term passes through unchanged; the scoring explanation documents both scores.
    assert payload["short_term"] == _short_term_stub()
    assert payload["limitup_watch"]["model"] == "snapshot_logit_S0"
    assert payload["limitup_watch"]["auto_order"] is False
    assert isinstance(payload["limitup_watch"]["top20"], list)
    formula = payload["strategy"]["action_score_formula"]
    assert "action_score" in formula and "final_score" in formula and "风险扣分" in formula and "筹码" in formula
    assert payload["strategy"].get("overheat_policy") == "soft_penalty_only"
    meta = payload["meta"]
    assert isinstance(meta.get("scoring_note"), str), "contract §1.2 requires meta.scoring_note explaining the two score fields"
    assert "action_score" in meta["scoring_note"] and "final_score" in meta["scoring_note"] and "短线" in meta["scoring_note"]


def test_build_market_payload_ranks_and_selects_by_action_score_with_short_term(v38_env, monkeypatch):
    svc = QuantService()
    cache = _action_market_cache()
    svc.cache = cache
    monkeypatch.setattr(svc, "ensure_cache", lambda: cache)
    monkeypatch.setattr(svc, "_maybe_persist_research", lambda *args, **kwargs: None)
    payload = svc.build_market_payload(_action_settings())
    _assert_action_payload(payload)
    assert payload["meta"]["fetched_at"] == "2026-12-28T12:00:00+08:00"
    assert payload["app"]["version"] == __version__
    assert payload["fund_model"] == {"name": "test-fund-model"}


def test_api_market_exposes_action_score_fields_and_short_term(v38_api_env, monkeypatch):
    client = v38_api_env.client
    root, root_token = _register_api(client, "root")
    # Per-user settings: min_score 80, max_positions 2 (so the payload-level selection is deterministic).
    auth.save_user_settings(root["id"], _action_settings())

    svc = service_module.get_service()
    cache = _action_market_cache()
    svc.cache = cache
    monkeypatch.setattr(svc, "ensure_cache", lambda: cache)
    monkeypatch.setattr(svc, "_maybe_persist_research", lambda *args, **kwargs: None)

    assert client.get("/api/market").status_code == 401
    resp = client.get("/api/market", headers=_bearer(root_token))
    assert resp.status_code == 200, resp.text[:300]
    payload = resp.json()
    _assert_action_payload(payload)
    assert payload["settings"]["min_score"] == 80.0 and payload["settings"]["max_positions"] == 2
    assert payload["app"]["version"] == __version__


# ===========================================================================
# 4. short_term.build_short_term: limit-up pool, momentum, risk flags, meta
# ===========================================================================
def _freeze_short_term(monkeypatch, *, state: str = "open"):
    fixed_now = datetime(2026, 12, 28, 12, 9, 0, tzinfo=SHANGHAI)
    monkeypatch.setattr(short_term, "now_cn", lambda: fixed_now)
    monkeypatch.setattr(short_term, "market_status", lambda now: {"state": state})
    return fixed_now


def test_short_term_limit_up_pool_tags_risk_flags_and_zt_stats(v38_env, monkeypatch):
    _freeze_short_term(monkeypatch, state="closed")
    df, histories, sentiment = _short_term_universe()
    out = short_term.build_short_term(df, histories, sentiment, today="2026-12-28")

    zt = out["limit_up"]
    assert [x["code"] for x in zt] == ["600868", "600000", "000001"], "limit_up keeps the board/seal order supplied by the sentiment pool"
    by_code = {x["code"]: x for x in zt}
    high, second, first = by_code["600868"], by_code["600000"], by_code["000001"]
    assert (high["tag"], second["tag"], first["tag"]) == ("高标", "2板", "首板")
    assert high["boards"] == 4 and high["symbol"] == "sh600868" and high["name"] == "梅雁吉祥"
    assert high["risk_flags"] == ["4板高标·高位波动极大", "炸板2次", "换手25%偏高"], high["risk_flags"]
    assert high["broken"] == 2 and high["seal_wan"] == 5000.0 and high["turnover_rate"] == 25.0
    # Snapshot enrichment by 6-digit code: flow/return fields copied onto the limit-up row.
    assert high["main_net_rate_pct"] == 8.0 and high["main_net_wan"] == 9000.0 and high["zdf_d5"] == 20.0 and high["zdf_d20"] == 15.0
    assert second["risk_flags"] == [] and second["boards"] == 2 and second["seal_wan"] == 9000.0
    assert first["tag"] == "首板" and first["boards"] == 1
    assert "封单偏小" in first["risk_flags"]  # seal_wan 2000 < 3000
    for item in zt:
        assert {"symbol", "code", "name", "price", "change_pct", "boards", "seal_wan", "broken", "turnover_rate", "industry", "amount_yi", "float_cap_yi", "first_seal", "tag", "risk_flags"} <= set(item)
        assert isinstance(item["risk_flags"], list) and item["tag"] in {"首板", "2板", "高标"}

    # Limit-up rows are observations only: none may leak into the momentum list.
    assert not {x["code"] for x in zt} & {x["code"] for x in out["momentum"]}

    meta = out["meta"]
    assert meta["model"] == short_term.SHORT_MODEL_NAME
    assert meta["trade_date"] == "2026-12-28" and meta["generated_at"] == "2026-12-28T12:09:00+08:00"
    assert meta["is_intraday"] is False and meta["market_state"] == "closed"
    assert "高风险" in meta["disclaimer"] and "不保证" in meta["disclaimer"]
    assert "不是自动买入推荐" in meta["note"] and "观察" in meta["note"]
    stats = meta["zt_stats"]
    assert stats["limit_up_count"] == 3 and stats["max_boards"] == 4
    assert stats["boards_distribution"] == {"4": 1, "2": 1, "1": 1}
    assert stats["prev_limit_up_count"] == 24 and stats["prev_limit_up_avg_chg_pct"] == 0.72
    assert stats["prev_limit_up_up_ratio_pct"] == 45.8 and stats["prev_limit_up_again_limit"] == 4
    assert stats["broken_board_pool"] == 5 and stats["broken_rate_pct"] == 10.5 and stats["source"] == "unit-test-zt-pool"

    # First-board study/disclaimer is embedded as a risk warning, never as a return promise.
    study = meta["first_board_backtest"]
    assert study["first_board"]["n"] == 538 and study["first_board"]["win_rate_pct"] == 43.3 and study["first_board"]["avg_oc_pct"] == -0.69
    assert study["all_limit_up"]["n"] == 646 and study["second_board"]["win_rate_pct"] == 49.4
    assert isinstance(study["sample"], str) and isinstance(study["note"], str)
    assert "仅观察/复盘" in study["note"] and "不构成买入推荐" in study["note"] and "历史样本" in study["note"] and "首板" in study["note"]
    assert "不构成自动买入推荐" in study["disclaimer"] and "历史样本≠未来收益" in study["disclaimer"]
    # Cross-check study (116-liquid-stock 2y sample, opposite sign) is embedded honestly alongside the 13-day sample.
    assert study["liquid116"]["first_board"]["n"] == 823 and "幸存者偏差" in study["liquid116"]["note"]


def test_short_term_momentum_filters_risk_flags_tags_scores_and_meta(v38_env, monkeypatch):
    _freeze_short_term(monkeypatch, state="open")
    df, histories, sentiment = _short_term_universe()
    out = short_term.build_short_term(df, histories, sentiment, today="2026-12-28")

    momentum = out["momentum"]
    codes = [x["code"] for x in momentum]
    assert codes == ["000010", "000011"], codes  # only the two eligible non-limit-up candidates
    assert len(momentum) <= 20 and [x["short_score"] for x in momentum] == sorted([x["short_score"] for x in momentum], reverse=True)
    assert all(0.0 <= x["short_score"] <= 100.0 for x in momentum)
    for item in momentum:
        assert set(item) == {"symbol", "code", "name", "price", "change_pct", "short_score", "tags", "risk_flags", "metrics"}
        assert isinstance(item["tags"], list) and isinstance(item["risk_flags"], list)
        metrics = item["metrics"]
        assert {"main_net_wan", "main_net_rate_pct", "main_net_5d_wan", "main_net_5d_rate_pct", "zdf_d5", "zdf_d10", "zdf_d20", "volume_ratio", "turnover_rate", "turnover_yi", "rsi14", "extension_ma20_pct", "ma_alignment"} <= set(metrics)

    clean_by, risky_by = momentum[0], momentum[1]
    clean, risky = (clean_by, risky_by) if clean_by["code"] == "000010" else (risky_by, clean_by)
    assert clean["symbol"] == "sz000010" and clean["name"] == "资金强势A"
    assert clean["price"] == 12.0 and clean["change_pct"] == 3.0
    assert clean["risk_flags"] == [], clean["risk_flags"]
    for tag in ("当日主力强流入", "5日资金持续", "量价齐升", "短线温和启动", "低位转强"):
        assert tag in clean["tags"], (tag, clean["tags"])
    assert clean["metrics"]["main_net_wan"] == 8000.0 and clean["metrics"]["main_net_rate_pct"] == 5.0
    assert clean["metrics"]["zdf_d5"] == 8.0 and clean["metrics"]["zdf_d20"] == 8.0
    assert clean["metrics"]["volume_ratio"] == 2.0 and clean["metrics"]["turnover_rate"] == 6.0
    assert clean["metrics"]["ma_alignment"] in {"多头排列", "短线走强", "趋势待确认"}
    assert clean["metrics"]["rsi14"] is not None and clean["metrics"]["extension_ma20_pct"] is not None

    assert risky["symbol"] == "sz000011" and risky["name"] == "资金强势B"
    for flag in ("5日涨幅 22.0%偏大", "今日涨幅 7.2%偏大·追入需等确认", "换手 25%偏高", "量比 7.0过高", "5日主力仍净流出"):
        assert flag in risky["risk_flags"], (flag, risky["risk_flags"])
    for tag in ("主力净流入", "量价齐升", "换手活跃"):
        assert tag in risky["tags"], (tag, risky["tags"])
    # Overheat penalties lower the score: the risky name must not outrank the clean one.
    assert clean["short_score"] > risky["short_score"]

    # Every hard-excluded name is absent from momentum.
    for excluded in ("600868", "600000", "000001", "000012", "000013", "000014", "000015", "000016", "000017", "000018"):
        assert excluded not in codes, excluded

    meta = out["meta"]
    assert meta["is_intraday"] is True and meta["market_state"] == "open"
    assert meta["trade_date"] == "2026-12-28" and meta["generated_at"] == "2026-12-28T12:09:00+08:00"
    assert "first_board_backtest" in meta and "zt_stats" in meta and "disclaimer" in meta


# ===========================================================================
# 5. trade_rules.generate_plan (pure)
# ===========================================================================
def _trade_stock(**overrides) -> dict:
    stock = {
        "symbol": "sh600570", "code": "600570", "name": "恒生电子", "price": 30.0, "change_pct": 2.1, "board": "主板",
        "asset_class": "stock", "plan": {"shares": 1000, "estimated_amount": 30000.0, "max_loss": 1200.0},
    }
    stock.update(overrides)
    return stock


def _trade_payload() -> dict:
    return {
        "advanced": [_trade_stock()],
        "universe": [
            _trade_stock(),
            {"symbol": "sh510300", "code": "510300", "name": "沪深300ETF", "price": 4.0, "asset_class": "fund", "board": "基金"},
        ],
        "fund_advanced": [],
        "settings": clean_settings(DEFAULT_SETTINGS),
        "short_term": _short_term_stub(),
    }


def test_generate_plan_prompt_stock_name_buy_sell_risk_checklist_and_backtest(v38_env):
    payload = _trade_payload()
    plan = trade_rules.generate_plan(payload, "600570", "v2_breakout_trail", shares=800, note="unit-test")
    assert plan["ok"] is True and plan["saved_plan_id"] is None
    assert plan["symbol"] == "sh600570" and plan["code"] == "600570" and plan["name"] == "恒生电子"
    assert plan["price"] == 30.0 and plan["change_pct"] == 2.1 and plan["board"] == "主板" and plan["asset_class"] == "stock"
    assert plan["note"] == "unit-test"
    # Same plan when the prefixed symbol is passed.
    assert trade_rules.generate_plan(payload, "sh600570", "v2_breakout_trail", shares=800, note="unit-test")["ths"]["prompt"] == plan["ths"]["prompt"]

    strategy = plan["strategy"]
    raw = strategy_lab.STRATEGY_BY_ID["v2_breakout_trail"]
    assert strategy["id"] == "v2_breakout_trail" and strategy["name"] == raw["name"] and strategy["group"] == "improved"
    assert strategy["ths_buy"] == raw["ths_buy"] and strategy["ths_sell"] == raw["ths_sell"]
    assert strategy["stop_loss_pct"] == 8.0 and strategy["trail_stop_pct"] == 8.0  # 0.08 stored -> 8.0 displayed
    assert strategy["max_hold_days"] is None and strategy["max_entry_gap_pct"] is None
    assert strategy["flow_required"] is False
    for key in ("buy_cn", "sell_cn", "definition", "thesis"):
        assert isinstance(strategy[key], str) and strategy[key]

    # 同花顺 prompt: stock name + code + buy condition + sell condition; no backtest/fee jargon.
    prompt = plan["ths"]["prompt"]
    assert prompt.startswith("恒生电子（600570）：")
    assert raw["ths_buy"] in prompt and raw["ths_sell"] in prompt
    assert "时买入" in prompt and "时卖出" in prompt
    assert "8%" in prompt and "移动止盈" in prompt and "止损" in prompt
    for banned in ("滑点", "佣金", "印花税", "回测", "样本外"):
        assert banned not in prompt, banned
    assert plan["ths"]["prompt_simple"].startswith("恒生电子（600570）：") and "时买入" in plan["ths"]["prompt_simple"] and "时卖出" in plan["ths"]["prompt_simple"]
    assert "股票名称" in plan["ths"]["note"] and "买入条件" in plan["ths"]["note"] and "卖出条件" in plan["ths"]["note"]

    risk = plan["risk"]
    assert risk["stop_loss_pct"] == 8.0 and risk["stop_price"] == round(30.0 * 0.92, 2) == 27.6
    assert risk["trail_stop_pct"] == 8.0 and risk["max_hold_days"] is None and risk["max_entry_gap_pct"] is None
    assert risk["shares"] == 800
    qrule = plan["quant_rule"]
    assert {"buy", "sell", "stop_loss", "take_profit", "max_hold", "entry_filter", "position_hint"} <= set(qrule)
    assert qrule["buy"] == raw["definition"] and qrule["sell"] == raw["sell_cn"]
    assert "8%" in qrule["stop_loss"] and "27.60" in qrule["stop_loss"]
    assert "移动止盈" in qrule["take_profit"] and "8%" in qrule["take_profit"]
    assert qrule["max_hold"] == "无固定持有期，按卖出信号"
    # Without max_entry_gap_pct the generic fallback entry filter is used.
    assert "涨停无法买入" in qrule["entry_filter"] and "5%" in qrule["entry_filter"]
    assert "参考仓位" in qrule["position_hint"] and "1000" in qrule["position_hint"]

    # Broker checklist: 同花顺 AI steps with the copyable prompt, price-risk lines and discipline lines.
    checklist = plan["broker_checklist"]
    assert [c["title"] for c in checklist] == ["同花顺 AI 策略编辑助手", "到价风控（券商条件单 / 同花顺价格预警）", "执行纪律"]
    assert checklist[0]["copy"] == prompt and "同花顺口令" in checklist[0]["copy_label"] and len(checklist[0]["steps"]) >= 3
    assert any("27.60" in line and "止损" in line for line in checklist[1]["lines"])
    assert any("移动止盈" in line and "8%" in line for line in checklist[1]["lines"])
    assert any("高开" in line for line in checklist[2]["lines"])
    assert any("1000" in line for line in checklist[2]["lines"])

    warnings = " ".join(plan["warnings"])
    assert "没有面向个人的官方自动交易API" in warnings and "不会代下单" in warnings
    assert "不代表未来收益" in warnings and "不构成投资建议" in warnings
    assert "股票名称" in warnings and "买入条件" in warnings and "卖出条件" in warnings
    assert "短线策略为高风险研究" not in warnings  # only for group=short_term
    assert "依赖历史资金流数据" not in warnings  # only when flow_required

    # No strategy report yet -> backtest is null; after one is persisted the window metrics are returned.
    assert plan["backtest"] is None
    report = {
        "id": "v2_breakout_trail", "name": raw["name"], "group": "improved",
        "full": {"metrics": {"total_return_pct": 12.34, "max_drawdown_pct": -8.5, "win_rate_pct": 55.5, "trades_closed": 20, "avg_holding_days": 4.2}},
        "train": {"metrics": {"total_return_pct": 6.5, "max_drawdown_pct": -6.0, "win_rate_pct": 52.0, "trades_closed": 11}},
        "oos": {"metrics": {"total_return_pct": 5.2, "max_drawdown_pct": -4.0, "win_rate_pct": 60.0, "trades_closed": 9}},
    }
    with db.write_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO strategy_reports(strategy_id,name,group_name,payload_json,updated_at) VALUES (?,?,?,?,?)",
            ("v2_breakout_trail", raw["name"], "improved", json.dumps(report, ensure_ascii=False), "2026-12-27T16:00:00+08:00"),
        )
    plan2 = trade_rules.generate_plan(payload, "600570", "v2_breakout_trail")
    bt = plan2["backtest"]
    assert bt is not None and bt["updated_at"] == "2026-12-27T16:00:00+08:00"
    assert set(bt) >= {"full", "train", "oos", "window_note"}
    assert bt["full"]["total_return_pct"] == 12.34 and bt["full"]["trades_closed"] == 20 and bt["full"]["win_rate_pct"] == 55.5
    assert bt["oos"]["total_return_pct"] == 5.2 and bt["train"]["total_return_pct"] == 6.5
    assert "全期" in bt["window_note"] and "样本外" in bt["window_note"] and "历史回测不等于未来收益" in bt["window_note"]
    assert "116只" in bt["window_note"]


def test_generate_plan_short_term_fields_max_hold_gap_warnings_and_percent_normalization(v38_env, monkeypatch):
    short_def = {
        "id": "_test_short_rule", "name": "短线资金动量测试策略", "group": "short_term", "source": "unit-test",
        "buy_cn": "放量突破20日高点", "sell_cn": "跌破10日均线",
        "ths_buy": "收盘价突破20日最高价且成交量大于5日均量1.5倍", "ths_sell": "收盘价跌破10日均线",
        "display_rule": "买入：放量突破；卖出：跌破10日线", "definition": "close>max(high,20)且vol>ma(vol,5)*1.5；close<ma10离场",
        "thesis": "短线资金动量测试。",
        "buy": lambda f: f["date"].astype(str) == "2026-01-05", "sell": lambda f: pd.Series(False, index=f.index),
        "stop_loss_pct": 0.05, "trail_stop_pct": 0.03, "max_hold_days": 2, "max_entry_gap_pct": 4.0,
        "flow_required": True, "params": {"max_positions": 3},
    }
    monkeypatch.setitem(strategy_lab.STRATEGY_BY_ID, "_test_short_rule", short_def)
    payload = _trade_payload()
    plan = trade_rules.generate_plan(payload, "600570", "_test_short_rule", note="short")
    strategy = plan["strategy"]
    assert strategy["id"] == "_test_short_rule" and strategy["group"] == "short_term"
    assert strategy["stop_loss_pct"] == 5.0 and strategy["trail_stop_pct"] == 3.0
    assert strategy["max_hold_days"] == 2 and strategy["max_entry_gap_pct"] == 4.0 and strategy["flow_required"] is True

    prompt = plan["ths"]["prompt"]
    assert prompt.startswith("恒生电子（600570）：")
    assert "收盘价突破20日最高价且成交量大于5日均量1.5倍时买入" in prompt
    assert "收盘价跌破10日均线时卖出" in prompt
    assert "最长持有 2 个交易日" in prompt and "到期次日开盘卖出" in prompt
    assert "收盘价跌破买入成本 5% 时止损卖出" in prompt and "回撤 3% 时移动止盈卖出" in prompt
    # Prompt/simple use the natural-language ths_* text, not the precise quant definition/backtest wording.
    assert "close>max" not in prompt and "ma(vol,5)" not in prompt
    assert plan["ths"]["prompt_simple"].startswith("恒生电子（600570）：") and "最长持有 2 个交易日" in plan["ths"]["prompt_simple"]

    risk = plan["risk"]
    assert risk["stop_loss_pct"] == 5.0 and risk["stop_price"] == round(30.0 * 0.95, 2) == 28.5
    assert risk["max_hold_days"] == 2 and risk["max_entry_gap_pct"] == 4.0
    assert risk["shares"] == 1000  # shares param None -> falls back to stock["plan"]["shares"]
    qrule = plan["quant_rule"]
    assert qrule["max_hold"] == "最长持有 2 个交易日"
    assert "高开超过 4% 不追" in qrule["entry_filter"] and "涨停无法买入" in qrule["entry_filter"]
    assert "5%" in qrule["stop_loss"] and "28.50" in qrule["stop_loss"]
    assert "移动止盈" in qrule["take_profit"] and "3%" in qrule["take_profit"]
    discipline = " ".join(plan["broker_checklist"][2]["lines"])
    assert "高开超过 4% 不追" in discipline and "最长持有 2 个交易日" in discipline

    warnings = " ".join(plan["warnings"])
    assert "短线策略为高风险研究" in warnings and "持有1–3日" in warnings and "首板样本" in warnings
    assert "依赖历史资金流数据" in warnings and "约最近120个交易日" in warnings

    # A strategy that already stores percent (8.0, not 0.08) must not be multiplied again.
    pct_def = {**short_def, "id": "_test_pct_rule", "name": "百分比口径测试", "stop_loss_pct": 8.0, "trail_stop_pct": None, "max_hold_days": None, "max_entry_gap_pct": None, "flow_required": False}
    monkeypatch.setitem(strategy_lab.STRATEGY_BY_ID, "_test_pct_rule", pct_def)
    pct_plan = trade_rules.generate_plan(payload, "600570", "_test_pct_rule")
    assert pct_plan["strategy"]["stop_loss_pct"] == 8.0 and pct_plan["risk"]["stop_loss_pct"] == 8.0
    assert pct_plan["risk"]["stop_price"] == 27.6
    assert pct_plan["quant_rule"]["max_hold"] == "无固定持有期，按卖出信号"


def test_generate_plan_rejects_unknown_symbol_strategy_and_funds(v38_env):
    payload = _trade_payload()
    with pytest.raises(ValueError, match="未找到该股票"):
        trade_rules.generate_plan(payload, "999999", "v2_breakout_trail")
    with pytest.raises(ValueError, match="未找到该股票"):
        trade_rules.generate_plan(payload, "", "v2_breakout_trail")
    with pytest.raises(ValueError, match="未知策略"):
        trade_rules.generate_plan(payload, "600570", "no_such_strategy")
    with pytest.raises(ValueError, match="未知策略"):
        trade_rules.generate_plan(payload, "600570", "")
    with pytest.raises(ValueError, match="只支持 A 股个股") as excinfo:
        trade_rules.generate_plan(payload, "510300", "v2_breakout_trail")
    assert "场内基金" in str(excinfo.value)
    assert _count("SELECT COUNT(*) FROM rule_trade_plans") == 0  # pure generation never persists


# ===========================================================================
# 6. Trade API: /api/trade/rule-plan + /api/trade/plans CRUD, isolation, permissions
# ===========================================================================
def _use_fake_trade_payload(monkeypatch) -> None:
    monkeypatch.setattr(main_module, "_payload", lambda http_request=None: _trade_payload())


def test_api_trade_rule_plan_login_required_member_allowed_and_errors(v38_api_env, monkeypatch):
    client = v38_api_env.client
    _use_fake_trade_payload(monkeypatch)
    root, root_token = _register_api(client, "root")
    member, member_token = _register_api(client, "member")
    assert member["role"] == "user"  # ordinary member, NOT admin
    mh, rh = _bearer(member_token), _bearer(root_token)

    # Login required for every /api/trade endpoint; 401 login_required (not admin-only 403).
    for method, path, payload in (
        ("POST", "/api/trade/rule-plan", {"symbol": "600570", "strategy_id": "v2_breakout_trail"}),
        ("GET", "/api/trade/plans", None),
        ("POST", "/api/trade/plans", {"symbol": "600570", "strategy_id": "v2_breakout_trail"}),
        ("PATCH", "/api/trade/plans/rtp_missing", {"status": "armed"}),
        ("DELETE", "/api/trade/plans/rtp_missing", None),
    ):
        resp = _request(client, method, path, None, payload)
        assert resp.status_code == 401 and resp.json()["code"] == "login_required", (method, path, resp.status_code, resp.text)

    # An ordinary member may generate a rule plan (not admin-only).
    resp = client.post("/api/trade/rule-plan", headers=mh, json={"symbol": "600570", "strategy_id": "v2_breakout_trail", "shares": 800, "note": "草稿"})
    assert resp.status_code == 200, resp.text
    plan = resp.json()
    assert plan["ok"] is True and plan["saved_plan_id"] is None
    assert plan["symbol"] == "sh600570" and plan["code"] == "600570" and plan["name"] == "恒生电子" and plan["price"] == 30.0
    prompt = plan["ths"]["prompt"]
    assert "恒生电子" in prompt and "600570" in prompt and "时买入" in prompt and "时卖出" in prompt
    assert plan["risk"]["stop_loss_pct"] == 8.0 and plan["risk"]["stop_price"] == 27.6 and plan["risk"]["shares"] == 800
    assert plan["strategy"]["stop_loss_pct"] == 8.0 and plan["backtest"] is None
    # Admin can generate too; generation never saves a plan.
    assert client.post("/api/trade/rule-plan", headers=rh, json={"symbol": "sh600570", "strategy_id": "v2_ma_trend"}).status_code == 200
    assert client.get("/api/trade/plans", headers=mh).json() == {"plans": [], "total": 0}
    assert _count("SELECT COUNT(*) FROM rule_trade_plans") == 0

    # Validation/domain errors are 400 with Chinese details.
    for payload, expected in (
        ({"symbol": "999999", "strategy_id": "v2_breakout_trail"}, "未找到该股票"),
        ({"symbol": "sh600570", "strategy_id": "no_such_strategy"}, "未知策略"),
        ({"symbol": "510300", "strategy_id": "v2_breakout_trail"}, "只支持 A 股个股"),
    ):
        resp = client.post("/api/trade/rule-plan", headers=mh, json=payload)
        assert resp.status_code == 400, (payload, resp.status_code, resp.text)
        assert expected in resp.json()["detail"], (payload, resp.text)
        assert "Traceback" not in resp.text


def test_api_trade_plans_crud_status_labels_and_per_user_isolation(v38_api_env, monkeypatch):
    client = v38_api_env.client
    _use_fake_trade_payload(monkeypatch)
    _root, root_token = _register_api(client, "root")
    member, member_token = _register_api(client, "member")
    outsider, outsider_token = _register_api(client, "outsider")
    assert member["role"] == "user" and outsider["role"] == "user"
    mh, oh, rh = _bearer(member_token), _bearer(outsider_token), _bearer(root_token)

    # --- save two plans as the ordinary member ---
    resp = client.post("/api/trade/plans", headers=mh, json={"symbol": "600570", "strategy_id": "v2_breakout_trail", "shares": 800, "note": "第一份"})
    assert resp.status_code == 200, resp.text
    saved = resp.json()
    assert set(saved) == {"ok", "plan"} and saved["ok"] is True
    plan_a = saved["plan"]
    pid_a = plan_a["id"]
    assert pid_a.startswith("rtp_")
    assert plan_a["status"] == "planned" and plan_a["status_label"] == "待设置" and plan_a["note"] == "第一份"
    assert plan_a["symbol"] == "sh600570" and plan_a["code"] == "600570" and plan_a["name"] == "恒生电子"
    assert plan_a["strategy_id"] == "v2_breakout_trail" and plan_a["strategy_name"] == strategy_lab.STRATEGY_BY_ID["v2_breakout_trail"]["name"]
    assert plan_a["created_at"] and plan_a["updated_at"]
    nested = plan_a["plan"]
    assert nested["saved_plan_id"] == pid_a and nested["ok"] is True
    assert "恒生电子（600570）" in nested["ths"]["prompt"]
    assert nested["risk"]["stop_price"] == 27.6 and nested["risk"]["shares"] == 800
    assert nested["strategy"]["id"] == "v2_breakout_trail" and nested["broker_checklist"] and nested["warnings"]

    resp = client.post("/api/trade/plans", headers=mh, json={"symbol": "sh600570", "strategy_id": "v2_ma_trend", "note": "第二份"})
    assert resp.status_code == 200, resp.text
    plan_b = resp.json()["plan"]
    pid_b = plan_b["id"]
    assert pid_b != pid_a and plan_b["note"] == "第二份" and plan_b["strategy_id"] == "v2_ma_trend"
    assert plan_b["plan"]["risk"]["shares"] == 1000  # fallback to stock plan shares

    # --- list: only own plans, newest first, stable fields ---
    resp = client.get("/api/trade/plans", headers=mh)
    assert resp.status_code == 200
    listed = resp.json()
    assert set(listed) == {"plans", "total"} and listed["total"] == 2
    assert [p["id"] for p in listed["plans"]] == [pid_b, pid_a], "list must be ordered created_at DESC (rowid tie-breaker)"
    for item in listed["plans"]:
        assert {"id", "symbol", "code", "name", "strategy_id", "strategy_name", "status", "status_label", "note", "created_at", "updated_at", "plan"} <= set(item)
        assert item["plan"]["saved_plan_id"] == item["id"]
        assert item["status"] == "planned" and item["status_label"] == "待设置"
    assert client.get(f"/api/trade/plans/{pid_a}", headers=mh).json()["plan"]["id"] == pid_a

    # --- per-user isolation: outsider AND the super admin cannot see or mutate the member's plans ---
    for other_headers in (oh, rh):
        assert client.get("/api/trade/plans", headers=other_headers).json() == {"plans": [], "total": 0}
        assert client.get(f"/api/trade/plans/{pid_a}", headers=other_headers).status_code == 404
        assert client.patch(f"/api/trade/plans/{pid_a}", headers=other_headers, json={"status": "armed"}).status_code == 404
        assert client.delete(f"/api/trade/plans/{pid_a}", headers=other_headers).status_code == 404
    # Even the owner's admin cannot touch it; nothing changed and DB rows belong to the member.
    assert [p["id"] for p in client.get("/api/trade/plans", headers=mh).json()["plans"]] == [pid_b, pid_a]
    assert _count("SELECT COUNT(*) FROM rule_trade_plans WHERE user_id=? AND status='planned'", (member["id"],)) == 2
    assert _count("SELECT COUNT(*) FROM rule_trade_plans") == 2
    assert _count("SELECT COUNT(*) FROM rule_trade_plans WHERE user_id<>?", (member["id"],)) == 0

    # --- status transitions and labels (contract §1.3 exact wording, confirmed by lead as final) ---
    labels = {"planned": "待设置", "armed": "已在券商或同花顺设置", "triggered": "已触发或已成交", "canceled": "已取消", "expired": "已过期"}
    for status in ("armed", "triggered", "canceled", "expired", "planned"):
        resp = client.patch(f"/api/trade/plans/{pid_a}", headers=mh, json={"status": status})
        assert resp.status_code == 200, (status, resp.text)
        data = resp.json()
        assert data["ok"] is True and data["plan"]["id"] == pid_a
        assert data["plan"]["status"] == status and data["plan"]["status_label"] == labels[status], (status, data["plan"]["status_label"])
        assert data["plan"]["updated_at"] and data["plan"]["plan"]["saved_plan_id"] == pid_a
    # note-only keeps status; combined status+note updates both.
    resp = client.patch(f"/api/trade/plans/{pid_a}", headers=mh, json={"note": "已设置同花顺预警"})
    assert resp.status_code == 200 and resp.json()["plan"]["status"] == "planned" and resp.json()["plan"]["note"] == "已设置同花顺预警"
    resp = client.patch(f"/api/trade/plans/{pid_a}", headers=mh, json={"status": "armed", "note": "已在同花顺设置"})
    assert resp.status_code == 200
    assert resp.json()["plan"]["status"] == "armed" and resp.json()["plan"]["status_label"] == labels["armed"]
    assert resp.json()["plan"]["note"] == "已在同花顺设置"

    # Invalid PATCH: empty body, unknown status, unknown id -> 400/404 with state unchanged.
    resp = client.patch(f"/api/trade/plans/{pid_a}", headers=mh, json={})
    assert resp.status_code == 400 and "status" in resp.json()["detail"] and "note" in resp.json()["detail"]
    resp = client.patch(f"/api/trade/plans/{pid_a}", headers=mh, json={"status": "done"})
    assert resp.status_code == 400 and "状态只能是" in resp.json()["detail"]
    assert client.patch("/api/trade/plans/rtp_missing", headers=mh, json={"status": "armed"}).status_code == 404
    after = client.get(f"/api/trade/plans/{pid_a}", headers=mh).json()["plan"]
    assert after["status"] == "armed" and after["note"] == "已在同花顺设置"

    # --- delete: cross-user 404 (even super admin), owner delete ok, repeat delete 404 ---
    assert client.delete(f"/api/trade/plans/{pid_a}", headers=rh).status_code == 404
    resp = client.delete(f"/api/trade/plans/{pid_a}", headers=mh)
    assert resp.status_code == 200 and resp.json() == {"ok": True, "deleted": pid_a}
    assert client.get(f"/api/trade/plans/{pid_a}", headers=mh).status_code == 404
    assert client.delete(f"/api/trade/plans/{pid_a}", headers=mh).status_code == 404
    remaining = client.get("/api/trade/plans", headers=mh).json()
    assert remaining["total"] == 1 and [p["id"] for p in remaining["plans"]] == [pid_b]
    assert client.get("/api/trade/plans", headers=oh).json() == {"plans": [], "total": 0}
    assert _count("SELECT COUNT(*) FROM rule_trade_plans") == 1


# ===========================================================================
# 7. Strategy engine: max_hold_days, max_entry_gap_pct, rank, catalog fields
# ===========================================================================
def _bt_dates() -> list[str]:
    return ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-01-09", "2026-01-12"]


def _bt_stock(symbol: str, dates: list[str], *, opens: list[float] | None = None, closes: list[float] | None = None,
              limit_pct: float = 0.10, rank_values: list[float] | None = None, name: str | None = None) -> dict:
    n = len(dates)
    if closes is None:
        closes = [10.0 + 0.1 * i for i in range(n)]
    if opens is None:
        opens = list(closes)
    ret1 = [0.0] + [round((closes[i] / closes[i - 1] - 1.0) * 100.0, 2) for i in range(1, n)]
    df = pd.DataFrame({
        "date": dates,
        "open": opens,
        "high": [max(o, c) + 0.1 for o, c in zip(opens, closes)],
        "low": [min(o, c) - 0.1 for o, c in zip(opens, closes)],
        "close": closes,
        "ret1": ret1,
        "limit_pct": limit_pct,
    })
    if rank_values is not None:
        df["rank_value"] = rank_values
    return {"meta": {"symbol": symbol, "code": symbol[-6:], "name": name or symbol}, "df": df}


def _bt_strategy(**overrides) -> dict:
    strategy = {
        "id": "_test_bt", "name": "回测引擎单元策略", "group": "improved",
        "buy_cn": "测试买入信号", "sell_cn": "测试卖出信号", "display_rule": "", "definition": "", "thesis": "",
        "buy": lambda f: f["date"].astype(str).isin(["2026-01-05"]),
        "sell": lambda f: pd.Series(False, index=f.index),
        "stop_loss_pct": None, "trail_stop_pct": None, "flow_required": False,
    }
    strategy.update(overrides)
    return strategy


def test_backtest_max_hold_days_exits_at_next_open(v38_env):
    dates = _bt_dates()
    closes = [10.0, 10.1, 10.3, 10.2, 10.5, 10.6]
    opens = [10.0, 10.05, 10.2, 10.3, 10.25, 10.45]
    stocks = {"sz000301": _bt_stock("sz000301", dates, opens=opens, closes=closes, name="持有期样本")}
    window = {"start": "2026-01-01", "end": "2026-01-31"}

    # max_hold_days = 1: buy at T+1 open (01-06), sell at the following open (01-07).
    one = strategy_lab.run_backtest(_bt_strategy(max_hold_days=1), stocks, **window)
    buys = [t for t in one["trades"] if t["side"] == "buy"]
    sells = [t for t in one["trades"] if t["side"] == "sell"]
    assert len(buys) == 1 and len(sells) == 1
    assert buys[0]["trade_date"] == "2026-01-06" and sells[0]["trade_date"] == "2026-01-07"
    assert sells[0]["entry_date"] == "2026-01-06" and sells[0]["hold_days"] == 1
    assert sells[0]["reason"] == "持有到期：最长1日，次日开盘卖出", sells[0]["reason"]
    assert sells[0]["price"] == pytest.approx(opens[2] * (1.0 - 0.0007), abs=0.002)
    assert one["metrics"]["trades_closed"] == 1 and one["metrics"]["avg_holding_days"] == 1.0
    assert one["metrics"]["open_positions"] == []

    # max_hold_days = 2: buy 01-06, hold 01-06 & 01-07, sell at 01-08 open.
    two = strategy_lab.run_backtest(_bt_strategy(max_hold_days=2), stocks, **window)
    sells2 = [t for t in two["trades"] if t["side"] == "sell"]
    assert len(sells2) == 1 and sells2[0]["trade_date"] == "2026-01-08" and sells2[0]["hold_days"] == 2
    assert sells2[0]["reason"] == "持有到期：最长2日，次日开盘卖出"
    assert sells2[0]["price"] == pytest.approx(opens[3] * (1.0 - 0.0007), abs=0.002)

    # No max_hold_days: the position stays open at the end of the window (no synthetic time exit).
    none = strategy_lab.run_backtest(_bt_strategy(), stocks, **window)
    assert [t for t in none["trades"] if t["side"] == "sell"] == []
    assert [p["symbol"] for p in none["metrics"]["open_positions"]] == ["sz000301"]
    assert none["metrics"]["open_positions"][0]["entry_date"] == "2026-01-06"


def test_backtest_max_entry_gap_pct_skips_high_open_and_records_event(v38_env):
    dates = _bt_dates()[:4]
    # Both signal at 01-05 close. 01-06 open: gap stock +8% vs prev close 10.0, ok stock +3%.
    gap = _bt_stock("sz000101", dates, opens=[10.0, 10.8, 10.9, 10.9], closes=[10.0, 10.7, 10.8, 10.8], name="高开样本")
    ok = _bt_stock("sz000102", dates, opens=[10.0, 10.3, 10.35, 10.4], closes=[10.0, 10.2, 10.3, 10.35], name="正常样本")
    stocks = {"sz000101": gap, "sz000102": ok}
    window = {"start": "2026-01-01", "end": "2026-01-31"}

    gated = strategy_lab.run_backtest(_bt_strategy(max_entry_gap_pct=5.0), stocks, **window)
    buy_symbols = [t["symbol"] for t in gated["trades"] if t["side"] == "buy"]
    assert buy_symbols == ["sz000102"], buy_symbols  # high open skipped, normal open filled
    skip_events = [e for e in gated["events"] if e["type"] == "buy_skipped_gap_too_high"]
    assert len(skip_events) == 1
    ev = skip_events[0]
    assert ev["symbol"] == "sz000101" and ev["date"] == "2026-01-06" and ev["gap_pct"] == pytest.approx(8.0, abs=0.01)
    assert all(e["symbol"] != "sz000101" for e in gated["trades"])
    assert [p["symbol"] for p in gated["metrics"]["open_positions"]] == ["sz000102"]
    buy = next(t for t in gated["trades"] if t["side"] == "buy")
    assert buy["trade_date"] == "2026-01-06" and buy["price"] == pytest.approx(10.3 * 1.0007, abs=0.002)

    # Control: without the gap filter both stocks fill at the 01-06 open.
    control = strategy_lab.run_backtest(_bt_strategy(), stocks, **window)
    assert sorted(t["symbol"] for t in control["trades"] if t["side"] == "buy") == ["sz000101", "sz000102"]
    assert [e for e in control["events"] if e["type"] == "buy_skipped_gap_too_high"] == []


def test_backtest_rank_prioritises_higher_rank_when_signals_exceed_slots(v38_env):
    dates = _bt_dates()[:4]
    base_closes = [10.0, 10.1, 10.2, 10.3]
    base_opens = [10.0, 10.05, 10.15, 10.25]
    # Insertion order A, B, C; B has the highest rank, C middle, A lowest.
    stocks = {
        "sz000201": _bt_stock("sz000201", dates, opens=base_opens, closes=base_closes, rank_values=[1.0] * 4, name="低rank"),
        "sz000202": _bt_stock("sz000202", dates, opens=base_opens, closes=base_closes, rank_values=[30.0] * 4, name="高rank"),
        "sz000203": _bt_stock("sz000203", dates, opens=base_opens, closes=base_closes, rank_values=[20.0] * 4, name="中rank"),
    }
    window = {"start": "2026-01-01", "end": "2026-01-31"}

    ranked = strategy_lab.run_backtest(
        _bt_strategy(rank=lambda f: f["rank_value"], params={"max_positions": 1}), stocks, **window
    )
    assert ranked["params"]["max_positions"] == 1  # strategy["params"] merged into run params
    buys = [t for t in ranked["trades"] if t["side"] == "buy"]
    assert [t["symbol"] for t in buys] == ["sz000202"], [t["symbol"] for t in buys]
    assert [p["symbol"] for p in ranked["metrics"]["open_positions"]] == ["sz000202"]
    assert [p["name"] for p in ranked["metrics"]["open_positions"]] == ["高rank"]
    assert len(buys) == 1  # only one slot, the highest-ranked signal gets it

    # Control: without a rank callable, insertion order wins (A fills first) — proving rank changed the outcome.
    unranked = strategy_lab.run_backtest(_bt_strategy(params={"max_positions": 1}), stocks, **window)
    assert [t["symbol"] for t in unranked["trades"] if t["side"] == "buy"] == ["sz000201"]

    # V3.8 short-term strategies expose a `score` callable instead of `rank`; the engine uses it for the same priority.
    scored = strategy_lab.run_backtest(
        _bt_strategy(score=lambda f: f["rank_value"], params={"max_positions": 1}), stocks, **window
    )
    assert [t["symbol"] for t in scored["trades"] if t["side"] == "buy"] == ["sz000202"]
    assert [p["symbol"] for p in scored["metrics"]["open_positions"]] == ["sz000202"]


def test_public_catalog_new_fields_and_strategies_api(v38_api_env, monkeypatch):
    catalog = strategy_lab.public_catalog()
    assert len(catalog) == len(strategy_lab.STRATEGIES) == 14
    assert {c["id"] for c in catalog} == set(strategy_lab.STRATEGY_BY_ID)
    assert {g: sum(1 for c in catalog if c["group"] == g) for g in ("user_example", "improved", "short_term")} == {"user_example": 9, "improved": 2, "short_term": 3}
    required = {"id", "name", "group", "source", "buy_cn", "sell_cn", "ths_buy", "ths_sell", "display_rule", "definition", "thesis", "flow_required", "stop_loss_pct", "trail_stop_pct", "max_hold_days", "max_entry_gap_pct", "backtest_window"}
    for entry in catalog:
        assert required <= set(entry), (entry["id"], required - set(entry))
        assert entry["ths_buy"] and entry["ths_sell"], entry["id"]
        assert entry["buy_cn"] and entry["sell_cn"] and entry["definition"], entry["id"]
        raw = strategy_lab.STRATEGY_BY_ID[entry["id"]]
        assert entry["max_hold_days"] == raw.get("max_hold_days")
        assert entry["max_entry_gap_pct"] == raw.get("max_entry_gap_pct")
    # When the short-term strategies are present in the final catalogue, they must carry the full rule metadata.
    for raw in strategy_lab.STRATEGIES:
        if raw.get("group") == "short_term":
            assert raw.get("ths_buy") and raw.get("ths_sell")
            assert raw.get("definition") and raw.get("thesis")
            assert int(raw.get("max_hold_days") or 0) >= 1
            assert raw.get("max_entry_gap_pct") is not None and float(raw["max_entry_gap_pct"]) > 0
            assert callable(raw.get("rank")) or callable(raw.get("score")) or raw.get("rank") is None  # rank/score optional
            cat = next(c for c in catalog if c["id"] == raw["id"])
            assert cat["group"] == "short_term" and cat["max_hold_days"] == raw["max_hold_days"] and cat["max_entry_gap_pct"] == raw["max_entry_gap_pct"]
    # Final V3.8 short-term research candidates: ids, 2-day hold, 5% max entry gap, 5% stop, flow required, research window.
    for sid in ("v38_flow_mom_strong", "v38_flow_mom_cool"):
        raw = strategy_lab.STRATEGY_BY_ID[sid]
        assert raw["group"] == "short_term" and raw["flow_required"] is True
        assert raw["max_hold_days"] == 2 and raw["max_entry_gap_pct"] == 5.0
        assert raw["stop_loss_pct"] == 0.05 and raw["trail_stop_pct"] is None
        assert raw["backtest_window"] == ["2026-07-03", "2026-12-25"]
        assert raw["ths_buy"] and raw["ths_sell"] and raw["definition"] and raw["thesis"]
        assert callable(raw["buy"]) and callable(raw["sell"]) and callable(raw["score"])
        cat = next(c for c in catalog if c["id"] == sid)
        assert cat["backtest_window"] == ["2026-07-03", "2026-12-25"] and cat["max_hold_days"] == 2 and cat["max_entry_gap_pct"] == 5.0
    # V3.8 afternoon user-preference aggressive candidate: chase / limit-up board, wider gap cap, same research window.
    chase = strategy_lab.STRATEGY_BY_ID["v38_aggressive_chase"]
    assert chase["group"] == "short_term" and chase["flow_required"] is True
    assert chase["max_hold_days"] == 2 and chase["max_entry_gap_pct"] == 9.0 and chase["stop_loss_pct"] == 0.05
    assert chase["backtest_window"] == ["2026-07-03", "2026-12-25"]
    assert chase["ths_buy"] and chase["ths_sell"] and chase["definition"] and chase["thesis"]
    assert callable(chase["buy"]) and callable(chase["sell"]) and callable(chase["score"])

    # --- /api/strategies: catalogue fields survive the index/API layer ---
    client = v38_api_env.client
    _user, token = _register_api(client, "root")
    headers = _bearer(token)
    resp = client.get("/api/strategies", headers=headers)
    assert resp.status_code == 200, resp.text[:300]
    body = resp.json()
    items = body["strategies"]
    assert [s["id"] for s in items] == [c["id"] for c in catalog]
    for s in items:
        assert "max_hold_days" in s and "max_entry_gap_pct" in s and "ths_buy" in s and "ths_sell" in s
        assert s["ths_buy"] and s["ths_sell"]
        assert "generated_at" in s and "windows" in s and "validated" in s
    short_items = {s["id"]: s for s in items if s["group"] == "short_term"}
    assert set(short_items) == {"v38_flow_mom_strong", "v38_flow_mom_cool", "v38_aggressive_chase"}
    assert all(s["flow_required"] is True and s["max_hold_days"] == 2 for s in short_items.values())
    assert all(s["max_entry_gap_pct"] == (9.0 if s["id"] == "v38_aggressive_chase" else 5.0) for s in short_items.values())
    assert next(s for s in items if s["id"] == "v38_flow_mom_strong")["validated"] is False  # research candidates are not "validated"

    # --- old report rows (written before V3.8 added the new fields) are backfilled from public_catalog ---
    strong = strategy_lab.STRATEGY_BY_ID["v38_flow_mom_strong"]
    old_report = {
        "id": "v38_flow_mom_strong", "name": strong["name"], "group": "short_term", "source": strong["source"],
        "buy_cn": strong["buy_cn"], "sell_cn": strong["sell_cn"], "display_rule": strong["display_rule"],
        "definition": strong["definition"], "thesis": strong["thesis"], "flow_required": True, "stop_loss_pct": 0.05,
        "full": {"metrics": {"total_return_pct": 14.5, "max_drawdown_pct": -21.45, "trades_closed": 221}},
        "train": {"metrics": {"total_return_pct": 2.0}}, "oos": {"metrics": {"total_return_pct": 12.6}},
        "generated_at": "2026-12-28T10:00:00+08:00",
    }
    with db.write_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO strategy_reports(strategy_id,name,group_name,payload_json,updated_at) VALUES (?,?,?,?,?)",
            ("v38_flow_mom_strong", strong["name"], "short_term", json.dumps(old_report, ensure_ascii=False), "2026-12-28T10:00:00+08:00"),
        )
    resp = client.get("/api/strategies/v38_flow_mom_strong", headers=headers)
    assert resp.status_code == 200, resp.text[:300]
    old_detail = resp.json()
    # Old payload metrics survive while rule metadata is filled from the current catalog.
    assert old_detail["full"]["metrics"]["total_return_pct"] == 14.5 and old_detail["full"]["metrics"]["trades_closed"] == 221
    assert old_detail["max_hold_days"] == 2 and old_detail["max_entry_gap_pct"] == 5.0
    assert old_detail["backtest_window"] == ["2026-07-03", "2026-12-25"]
    assert old_detail["trail_stop_pct"] is None and old_detail["flow_required"] is True
    assert old_detail["ths_buy"] == strong["ths_buy"] and old_detail["definition"] == strong["definition"]

    # --- /api/strategies/{id}: evaluated report payload must also return max_hold_days / max_entry_gap_pct ---
    # Build a long synthetic history spanning train + OOS so evaluate_windows runs all three windows.
    all_dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2025-03-03", "2026-12-25")]
    closes = [10.0 + 0.005 * i + 0.3 * math.sin(i / 7.0) for i in range(len(all_dates))]
    opens = [closes[0]] + closes[:-1]
    stock = _bt_stock("sz000999", all_dates, opens=opens, closes=closes, name="策略详情样本")
    test_strategy = {
        "id": "_test_catalog_detail", "name": "详情字段测试策略", "group": "short_term", "source": "unit-test",
        "buy_cn": "测试买入", "sell_cn": "测试卖出", "ths_buy": "测试买入条件", "ths_sell": "测试卖出条件",
        "display_rule": "买入：测试；卖出：测试", "definition": "测试定义", "thesis": "测试逻辑",
        "buy": lambda f: f["date"].astype(str).isin(["2025-03-04", "2026-01-06"]),
        "sell": lambda f: pd.Series(False, index=f.index),
        "stop_loss_pct": 0.05, "trail_stop_pct": 0.03, "max_hold_days": 2, "max_entry_gap_pct": 4.0, "flow_required": False,
    }
    evaluated = strategy_lab.evaluate_windows(test_strategy, {"sz000999": stock})
    assert evaluated["full"]["metrics"]["trades_closed"] >= 1 and evaluated["train"]["metrics"]["trades_closed"] >= 1
    assert evaluated["oos"]["metrics"]["trades_closed"] >= 1
    assert evaluated.get("max_hold_days") == 2, "evaluate_windows must persist max_hold_days for /api/strategies/{id}"
    assert evaluated.get("max_entry_gap_pct") == 4.0, "evaluate_windows must persist max_entry_gap_pct for /api/strategies/{id}"
    with db.write_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO strategy_reports(strategy_id,name,group_name,payload_json,updated_at) VALUES (?,?,?,?,?)",
            (test_strategy["id"], test_strategy["name"], test_strategy["group"], json.dumps(evaluated, ensure_ascii=False), "2026-12-28T10:00:00+08:00"),
        )
    resp = client.get(f"/api/strategies/{test_strategy['id']}", headers=headers)
    assert resp.status_code == 200, resp.text[:300]
    detail = resp.json()
    assert detail["id"] == test_strategy["id"] and detail["group"] == "short_term"
    assert detail["max_hold_days"] == 2 and detail["max_entry_gap_pct"] == 4.0, "detail endpoint must return the new rule fields"
    assert detail["ths_buy"] == "测试买入条件" and detail["ths_sell"] == "测试卖出条件" and detail["definition"] == "测试定义" and detail["thesis"] == "测试逻辑"
    assert {"full", "train", "oos"} <= set(detail) and detail["updated_at"] == "2026-12-28T10:00:00+08:00"
    # Unknown strategy detail still 404s.
    assert client.get("/api/strategies/no_such_strategy", headers=headers).status_code == 404


# ===========================================================================
# 8. Market-sentiment cache carries the new limit-up fields (cached path, no network)
# ===========================================================================
def test_market_sentiment_cache_with_limit_up_rows_is_reused(v38_env, monkeypatch):
    fixed_now = datetime(2026, 12, 28, 12, 0, 0, tzinfo=SHANGHAI)
    monkeypatch.setattr(deep_engine, "now_cn", lambda: fixed_now)
    monkeypatch.setattr(deep_engine, "iso_now", lambda: fixed_now.isoformat(timespec="seconds"))
    monkeypatch.setattr(deep_engine, "is_trading_time", lambda *args, **kwargs: False)
    payload = {
        "available": True, "trade_date": "20261228", "limit_up_pool": 41,
        "boards_distribution": {"1": 37, "2": 3, "3": 1}, "prev_limit_up_again_limit": 4,
        "limit_up_rows": [{"code": "600868", "symbol": "sh600868", "name": "梅雁吉祥", "boards": 4, "seal_wan": 5000.0}],
    }
    with db.write_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO market_sentiment(trade_date,payload_json,fetched_at) VALUES (?,?,?)",
            ("20261228", json.dumps(payload, ensure_ascii=False), fixed_now.isoformat(timespec="seconds")),
        )
    out = deep_engine.get_market_sentiment("20261228")
    assert out["available"] is True and out["source"] == "cache"
    assert out["limit_up_rows"] == payload["limit_up_rows"]
    assert out["boards_distribution"] == payload["boards_distribution"] and out["prev_limit_up_again_limit"] == 4
