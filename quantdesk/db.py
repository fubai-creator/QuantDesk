"""SQLite database (WAL) for accounts, orders, executions, risk brackets and factor evidence."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import DB_PATH
from .market import iso_now

WRITE_LOCK = threading.RLock()
SCHEMA_VERSION = 14


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    broker TEXT NOT NULL DEFAULT 'QuantDesk PaperBroker',
    account_type TEXT NOT NULL CHECK(account_type IN ('paper','manual_live','qmt_real')),
    account_no_masked TEXT NOT NULL DEFAULT '',
    initial_cash REAL NOT NULL,
    cash REAL NOT NULL,
    realized_pnl REAL NOT NULL DEFAULT 0,
    auto_enabled INTEGER NOT NULL DEFAULT 0,
    auto_allow_risk_off INTEGER NOT NULL DEFAULT 0,
    auto_max_new_positions INTEGER NOT NULL DEFAULT 2,
    auto_max_position_pct REAL NOT NULL DEFAULT 25.0,
    auto_risk_pct REAL NOT NULL DEFAULT 1.0,
    auto_tp_mode TEXT NOT NULL DEFAULT 'half',
    auto_trail_pct REAL NOT NULL DEFAULT 5.0,
    auto_last_run TEXT,
    auto_last_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    meta_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS lots (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    name TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    shares INTEGER NOT NULL CHECK(shares > 0),
    unit_cost REAL NOT NULL,
    order_id TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lots_account_symbol ON lots(account_id,symbol);
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    name TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('buy','sell')),
    order_type TEXT NOT NULL DEFAULT 'LIMIT',
    price REAL NOT NULL,
    shares INTEGER NOT NULL,
    filled_shares INTEGER NOT NULL DEFAULT 0,
    filled_price REAL,
    status TEXT NOT NULL DEFAULT 'pending_manual',
    source TEXT NOT NULL DEFAULT 'manual',
    reason TEXT NOT NULL DEFAULT '',
    plan_json TEXT NOT NULL DEFAULT '{}',
    risk_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    filled_at TEXT,
    broker_order_id TEXT,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_orders_account_created ON orders(account_id,created_at DESC);
CREATE INDEX IF NOT EXISTS idx_orders_account_status ON orders(account_id,status);
CREATE TABLE IF NOT EXISTS fills (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('buy','sell')),
    price REAL NOT NULL,
    shares INTEGER NOT NULL,
    amount REAL NOT NULL,
    commission REAL NOT NULL,
    transfer_fee REAL NOT NULL,
    stamp_duty REAL NOT NULL,
    total_fee REAL NOT NULL,
    realized_pnl REAL,
    trade_date TEXT NOT NULL,
    executed_at TEXT NOT NULL,
    broker_fill_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_fills_account_time ON fills(account_id,executed_at DESC);
CREATE TABLE IF NOT EXISTS brackets (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    entry_order_id TEXT NOT NULL,
    entry_price REAL NOT NULL,
    stop_price REAL NOT NULL,
    initial_stop REAL NOT NULL,
    target_price REAL NOT NULL,
    target_hit INTEGER NOT NULL DEFAULT 0,
    peak_price REAL NOT NULL,
    trail_pct REAL NOT NULL DEFAULT 5.0,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_brackets_active ON brackets(account_id,symbol) WHERE status='active';
CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    account_id TEXT,
    event TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_account_time ON audit_logs(account_id,id DESC);
CREATE TABLE IF NOT EXISTS fund_flow_daily (
    symbol TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    close REAL,
    change_pct REAL,
    main_net REAL,
    main_net_pct REAL,
    super_large_net REAL,
    super_large_pct REAL,
    large_net REAL,
    large_pct REAL,
    medium_net REAL,
    medium_pct REAL,
    small_net REAL,
    small_pct REAL,
    PRIMARY KEY(symbol,trade_date)
);
CREATE TABLE IF NOT EXISTS minute_bars (
    symbol TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    minute TEXT NOT NULL,
    price REAL NOT NULL,
    volume REAL NOT NULL,
    amount REAL NOT NULL,
    PRIMARY KEY(symbol,trade_date,minute)
);
CREATE TABLE IF NOT EXISTS news_items (
    id TEXT PRIMARY KEY,
    symbol TEXT NOT NULL,
    kind TEXT NOT NULL,
    published_at TEXT NOT NULL,
    title TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    risk_level INTEGER NOT NULL DEFAULT 0,
    sentiment TEXT NOT NULL DEFAULT 'neutral',
    summary TEXT NOT NULL DEFAULT '',
    fetched_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_news_symbol_date ON news_items(symbol,published_at DESC);
CREATE TABLE IF NOT EXISTS research_reports (
    id TEXT PRIMARY KEY,
    symbol TEXT NOT NULL,
    published_at TEXT NOT NULL,
    institution TEXT NOT NULL DEFAULT '',
    rating TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    industry TEXT NOT NULL DEFAULT '',
    eps_2026 REAL,
    eps_2027 REAL,
    pe_2026 REAL,
    url TEXT NOT NULL DEFAULT '',
    fetched_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_research_symbol_date ON research_reports(symbol,published_at DESC);
CREATE TABLE IF NOT EXISTS deep_fetch_log (
    symbol TEXT NOT NULL,
    kind TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(symbol,kind)
);
CREATE TABLE IF NOT EXISTS factor_snapshots (
    snapshot_at TEXT NOT NULL,
    symbol TEXT NOT NULL,
    final_rank INTEGER,
    name TEXT NOT NULL,
    quant_score REAL,
    technical_score REAL,
    order_flow_score REAL,
    chip_score REAL,
    news_score REAL,
    final_score REAL,
    execution_ok INTEGER NOT NULL DEFAULT 0,
    selected INTEGER NOT NULL DEFAULT 0,
    factors_json TEXT NOT NULL DEFAULT '{}',
    deep_json TEXT NOT NULL DEFAULT '{}',
    block_reasons_json TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY(snapshot_at,symbol)
);
CREATE INDEX IF NOT EXISTS idx_factor_snapshots_symbol_time ON factor_snapshots(symbol,snapshot_at DESC);
CREATE TABLE IF NOT EXISTS signals (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    market_fetched_at TEXT NOT NULL,
    symbol TEXT NOT NULL,
    name TEXT NOT NULL,
    action TEXT NOT NULL,
    final_score REAL,
    plan_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'active'
);
CREATE TABLE IF NOT EXISTS market_sentiment (
    trade_date TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);
-- ------------------------- Real broker gateway (QMT) mirror tables -------------------------
CREATE TABLE IF NOT EXISTS broker_account_snapshots (
    account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    fetched_at TEXT NOT NULL,
    broker TEXT NOT NULL DEFAULT 'QMT',
    cash REAL NOT NULL DEFAULT 0,
    available_cash REAL NOT NULL DEFAULT 0,
    frozen_cash REAL NOT NULL DEFAULT 0,
    market_value REAL NOT NULL DEFAULT 0,
    total_asset REAL NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'CNY',
    raw_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS broker_positions (
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    volume INTEGER NOT NULL DEFAULT 0,
    can_use_volume INTEGER NOT NULL DEFAULT 0,
    frozen_volume INTEGER NOT NULL DEFAULT 0,
    avg_price REAL NOT NULL DEFAULT 0,
    market_value REAL NOT NULL DEFAULT 0,
    open_price REAL,
    raw_json TEXT NOT NULL DEFAULT '{}',
    fetched_at TEXT NOT NULL,
    PRIMARY KEY(account_id,symbol)
);
CREATE TABLE IF NOT EXISTS broker_orders (
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    broker_order_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL DEFAULT '',
    order_volume INTEGER NOT NULL DEFAULT 0,
    traded_volume INTEGER NOT NULL DEFAULT 0,
    price REAL,
    traded_price REAL,
    order_status INTEGER,
    status_label TEXT NOT NULL DEFAULT '',
    status_msg TEXT NOT NULL DEFAULT '',
    order_remark TEXT NOT NULL DEFAULT '',
    order_sysid TEXT NOT NULL DEFAULT '',
    raw_json TEXT NOT NULL DEFAULT '{}',
    fetched_at TEXT NOT NULL,
    PRIMARY KEY(account_id,broker_order_id)
);
CREATE TABLE IF NOT EXISTS broker_trades (
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    broker_trade_id TEXT NOT NULL,
    broker_order_id TEXT NOT NULL DEFAULT '',
    symbol TEXT NOT NULL,
    side TEXT NOT NULL DEFAULT '',
    volume INTEGER NOT NULL DEFAULT 0,
    price REAL NOT NULL DEFAULT 0,
    amount REAL NOT NULL DEFAULT 0,
    traded_time TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}',
    fetched_at TEXT NOT NULL,
    PRIMARY KEY(account_id,broker_trade_id)
);
CREATE TABLE IF NOT EXISTS broker_connections (
    account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    last_attempt_at TEXT,
    last_success_at TEXT,
    last_error TEXT NOT NULL DEFAULT '',
    terminal_path TEXT NOT NULL DEFAULT '',
    latency_ms REAL
);
-- ------------------------- AI conversation memory -------------------------
CREATE TABLE IF NOT EXISTS ai_conversations (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '今日作战会议',
    model TEXT NOT NULL DEFAULT '',
    model_display TEXT NOT NULL DEFAULT '',
    base_report_id TEXT,
    market_fetched_at TEXT,
    pinned INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES ai_conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK(role IN ('user','assistant')),
    content TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'followup',
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_messages_conv ON ai_messages(conversation_id,id);
-- ------------------------- V3.6 Accounts, sessions, per-user settings & admin audit -------------------------
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('admin','user')),
    super_admin INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','disabled')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_login_at TEXT,
    created_by TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_lower ON users(lower(username));
CREATE TABLE IF NOT EXISTS user_sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT,
    ip TEXT NOT NULL DEFAULT '',
    user_agent TEXT NOT NULL DEFAULT '',
    device_id TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_user_sessions_user ON user_sessions(user_id, revoked_at, expires_at);
CREATE TABLE IF NOT EXISTS user_settings (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    settings_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS system_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS admin_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_user_id TEXT,
    actor_username TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    target_user_id TEXT,
    target_username TEXT NOT NULL DEFAULT '',
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_admin_events_time ON admin_events(id DESC);
-- ------------------------- V3.9.2 TOTP two-factor auth + short-lived login challenges -------------------------
CREATE TABLE IF NOT EXISTS user_totp (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    secret TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 0,
    recovery_hashes_json TEXT NOT NULL DEFAULT '[]',
    last_used_counter INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS login_challenges (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    ip TEXT NOT NULL DEFAULT '',
    user_agent TEXT NOT NULL DEFAULT '',
    device_id TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_login_challenges_expires ON login_challenges(expires_at);
-- ------------------------- Broker-native conditional order rule packs (user enters on broker app) -------------------------
CREATE TABLE IF NOT EXISTS conditional_rules (
    id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL,
    group_title TEXT NOT NULL DEFAULT '今日券商条件单',
    market_fetched_at TEXT NOT NULL DEFAULT '',
    symbol TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    rule_type TEXT NOT NULL,
    rule_label TEXT NOT NULL,
    broker_function TEXT NOT NULL DEFAULT '',
    side TEXT NOT NULL CHECK(side IN ('buy','sell')),
    trigger_type TEXT NOT NULL,
    trigger_text TEXT NOT NULL,
    trigger_price REAL,
    trigger_low REAL,
    trigger_high REAL,
    limit_price REAL,
    price_type TEXT NOT NULL DEFAULT '限价',
    shares INTEGER NOT NULL DEFAULT 0,
    validity TEXT NOT NULL DEFAULT '',
    activate_at REAL,
    trail_pct REAL,
    broker_instruction TEXT NOT NULL DEFAULT '',
    risk_note TEXT NOT NULL DEFAULT '',
    params_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','armed','triggered','canceled','expired')),
    broker TEXT NOT NULL DEFAULT '',
    broker_ref TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    armed_at TEXT,
    triggered_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_conditional_group ON conditional_rules(group_id,sort_order,id);
CREATE INDEX IF NOT EXISTS idx_conditional_status ON conditional_rules(status);
-- ------------------------- V3.2 Strategy lab: backtest reports -------------------------
CREATE TABLE IF NOT EXISTS strategy_reports (
    strategy_id TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    group_name TEXT NOT NULL DEFAULT 'improved',
    payload_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
-- ------------------------- V3.2 Forward paper simulation (virtual money only) -------------------------
CREATE TABLE IF NOT EXISTS sim_accounts (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    strategy_id TEXT NOT NULL,
    strategy_name TEXT NOT NULL DEFAULT '',
    initial_cash REAL NOT NULL DEFAULT 100000,
    cash REAL NOT NULL DEFAULT 100000,
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','stopped')),
    params_json TEXT NOT NULL DEFAULT '{}',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    started_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_run_at TEXT,
    last_signal_date TEXT,
    last_equity_date TEXT
);
CREATE TABLE IF NOT EXISTS sim_positions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT NOT NULL REFERENCES sim_accounts(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    shares INTEGER NOT NULL DEFAULT 0,
    entry_price REAL NOT NULL DEFAULT 0,
    entry_date TEXT NOT NULL DEFAULT '',
    cost_basis REAL NOT NULL DEFAULT 0,
    peak_close REAL NOT NULL DEFAULT 0,
    stop_price REAL,
    last_price REAL NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    UNIQUE(account_id,symbol)
);
CREATE TABLE IF NOT EXISTS sim_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT NOT NULL REFERENCES sim_accounts(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('buy','sell')),
    trade_date TEXT NOT NULL,
    entry_date TEXT NOT NULL DEFAULT '',
    price REAL NOT NULL DEFAULT 0,
    shares INTEGER NOT NULL DEFAULT 0,
    amount REAL NOT NULL DEFAULT 0,
    fee REAL NOT NULL DEFAULT 0,
    pnl REAL,
    pnl_pct REAL,
    hold_days INTEGER,
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sim_trades_account ON sim_trades(account_id,trade_date,id);
CREATE TABLE IF NOT EXISTS sim_pending_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT NOT NULL REFERENCES sim_accounts(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('buy','sell')),
    signal_date TEXT NOT NULL,
    execute_after TEXT NOT NULL,
    signal_price REAL,
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','filled','skipped','expired')),
    note TEXT NOT NULL DEFAULT '',
    fill_date TEXT,
    fill_price REAL,
    fill_shares INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sim_pending_account ON sim_pending_orders(account_id,status,id);
CREATE TABLE IF NOT EXISTS sim_equity (
    account_id TEXT NOT NULL REFERENCES sim_accounts(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    equity REAL NOT NULL,
    cash REAL NOT NULL,
    market_value REAL NOT NULL DEFAULT 0,
    benchmark REAL,
    invested_pct REAL NOT NULL DEFAULT 0,
    PRIMARY KEY(account_id,date)
);
CREATE TABLE IF NOT EXISTS sim_signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT NOT NULL REFERENCES sim_accounts(id) ON DELETE CASCADE,
    signal_date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    action TEXT NOT NULL,
    price REAL,
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(account_id,signal_date,symbol,action)
);
-- ------------------------- V3.3 Daily review / execution-drift snapshots -------------------------
CREATE TABLE IF NOT EXISTS review_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT NOT NULL,
    strategy_id TEXT NOT NULL DEFAULT '',
    trade_date TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'warming',
    health_score INTEGER NOT NULL DEFAULT 100,
    payload_json TEXT NOT NULL,
    UNIQUE(account_id,trade_date)
);
CREATE INDEX IF NOT EXISTS idx_review_account ON review_snapshots(account_id,trade_date);
-- ------------------------- V3.8 rule-based trade plans (per-user, no broker execution) -------------------------
CREATE TABLE IF NOT EXISTS rule_trade_plans (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    code TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL DEFAULT '',
    strategy_id TEXT NOT NULL DEFAULT '',
    strategy_name TEXT NOT NULL DEFAULT '',
    plan_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'planned' CHECK(status IN ('planned','armed','triggered','canceled','expired')),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rule_trade_plans_user ON rule_trade_plans(user_id, created_at DESC);
-- ------------------------- V3.10 Open API bridge: API keys, risk gates, idempotency & API audit -------------------------
CREATE TABLE IF NOT EXISTS api_keys (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    label TEXT NOT NULL DEFAULT '',
    key_prefix TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    scopes_json TEXT NOT NULL DEFAULT '["read"]',
    allowed_ips_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT,
    last_used_at TEXT,
    last_used_ip TEXT NOT NULL DEFAULT '',
    rotated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_api_keys_user ON api_keys(user_id, created_at DESC);
CREATE TABLE IF NOT EXISTS bridge_settings (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    trading_enabled INTEGER NOT NULL DEFAULT 0,
    risk_ack_version TEXT NOT NULL DEFAULT '',
    risk_ack_at TEXT,
    risk_ack_source TEXT NOT NULL DEFAULT '',
    risk_ack_ip TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bridge_accounts (
    account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    bound_by TEXT,
    bound_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bridge_accounts_user ON bridge_accounts(user_id);
CREATE TABLE IF NOT EXISTS bridge_idempotency (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    client_order_id TEXT NOT NULL,
    endpoint TEXT NOT NULL DEFAULT 'orders',
    account_id TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    amount REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'in_progress' CHECK(status IN ('in_progress','succeeded','failed')),
    http_status INTEGER,
    order_id TEXT,
    broker_order_id TEXT,
    response_json TEXT NOT NULL DEFAULT '{}',
    error_code TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, client_order_id)
);
CREATE INDEX IF NOT EXISTS idx_bridge_idempotency_user_time ON bridge_idempotency(user_id, created_at);
CREATE TABLE IF NOT EXISTS api_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    user_id TEXT,
    key_id TEXT,
    method TEXT NOT NULL DEFAULT '',
    path TEXT NOT NULL DEFAULT '',
    status INTEGER,
    ip TEXT NOT NULL DEFAULT '',
    detail_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_api_audit_user_time ON api_audit(user_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_api_audit_time ON api_audit(id DESC);
"""


def _now() -> str:
    return iso_now()


def init_db() -> None:
    with WRITE_LOCK:
        conn = _connect()
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.executescript(SCHEMA)
            # V3.5 lightweight migration: add pinned flag to existing conversation tables.
            try:
                cols = {r[1] for r in conn.execute("PRAGMA table_info(ai_conversations)").fetchall()}
                if "pinned" not in cols:
                    conn.execute("ALTER TABLE ai_conversations ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
                # V3.6: per-user conversation ownership (legacy rows keep '' until the first admin claims them).
                if "user_id" not in cols:
                    conn.execute("ALTER TABLE ai_conversations ADD COLUMN user_id TEXT NOT NULL DEFAULT ''")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_ai_conversations_user ON ai_conversations(user_id, pinned DESC, updated_at DESC)")
            except sqlite3.Error:
                pass
            # V3.7: super administrator flag + invariant (exactly one active admin is protected).
            try:
                user_cols = {r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
                if "super_admin" not in user_cols:
                    conn.execute("ALTER TABLE users ADD COLUMN super_admin INTEGER NOT NULL DEFAULT 0")
                # Normalise malformed rows, keep at most one flag, then promote the earliest
                # active administrator when nobody is flagged (migration from schema <= v9).
                conn.execute("UPDATE users SET super_admin=0 WHERE super_admin=1 AND (role<>'admin' OR status<>'active')")
                supers = conn.execute("SELECT id FROM users WHERE super_admin=1 ORDER BY created_at ASC, rowid ASC").fetchall()
                if len(supers) > 1:
                    for extra in supers[1:]:
                        conn.execute("UPDATE users SET super_admin=0 WHERE id=?", (extra[0],))
                if not supers:
                    row = conn.execute("SELECT id FROM users WHERE role='admin' AND status='active' ORDER BY created_at ASC, rowid ASC LIMIT 1").fetchone()
                    if row is None:
                        # No active admin at all: recover the earliest administrator so the instance
                        # stays manageable after upgrading, without touching normal member accounts.
                        row = conn.execute("SELECT id FROM users WHERE role='admin' ORDER BY created_at ASC, rowid ASC LIMIT 1").fetchone()
                        if row is not None:
                            conn.execute("UPDATE users SET status='active', super_admin=1 WHERE id=?", (row[0],))
                    else:
                        conn.execute("UPDATE users SET super_admin=1 WHERE id=?", (row[0],))
            except sqlite3.Error:
                pass
            # V3.9: stable device id per browser/APK install so the same device replaces its own
            # session instead of consuming an extra login slot. Legacy rows keep ''.
            try:
                sess_cols = {r[1] for r in conn.execute("PRAGMA table_info(user_sessions)").fetchall()}
                if "device_id" not in sess_cols:
                    conn.execute("ALTER TABLE user_sessions ADD COLUMN device_id TEXT NOT NULL DEFAULT ''")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_user_sessions_device ON user_sessions(user_id, device_id, revoked_at, expires_at)")
            except sqlite3.Error:
                pass
            conn.execute("INSERT OR IGNORE INTO schema_migrations(version,applied_at) VALUES (?,?)", (SCHEMA_VERSION, _now()))
            conn.commit()
        finally:
            conn.close()


@contextmanager
def write_conn() -> Iterator[sqlite3.Connection]:
    init_db()
    with WRITE_LOCK:
        conn = _connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


@contextmanager
def read_conn() -> Iterator[sqlite3.Connection]:
    init_db()
    conn = _connect()
    try:
        yield conn
    finally:
        conn.close()


def audit(conn: sqlite3.Connection, event: str, account_id: str | None = None, payload: dict[str, Any] | None = None) -> str:
    """Append an event to the tamper-evident hash chain."""

    ts = _now()
    payload_json = json.dumps(payload or {}, ensure_ascii=False, sort_keys=True, default=str)
    previous = conn.execute("SELECT hash FROM audit_logs ORDER BY id DESC LIMIT 1").fetchone()
    prev_hash = previous["hash"] if previous else "GENESIS"
    digest = hashlib.sha256(f"{prev_hash}|{ts}|{account_id or ''}|{event}|{payload_json}".encode("utf-8")).hexdigest()
    conn.execute(
        "INSERT INTO audit_logs(ts,account_id,event,payload_json,prev_hash,hash) VALUES (?,?,?,?,?,?)",
        (ts, account_id, event, payload_json, prev_hash, digest),
    )
    return digest


def verify_audit_chain() -> dict[str, Any]:
    """Recompute every audit hash; returns status and first broken id if any."""

    with read_conn() as conn:
        rows = conn.execute("SELECT * FROM audit_logs ORDER BY id ASC").fetchall()
    prev = "GENESIS"
    for row in rows:
        expected = hashlib.sha256(f"{prev}|{row['ts']}|{row['account_id'] or ''}|{row['event']}|{row['payload_json']}".encode("utf-8")).hexdigest()
        if expected != row["hash"] or row["prev_hash"] != prev:
            return {"ok": False, "count": len(rows), "broken_id": row["id"]}
        prev = row["hash"]
    return {"ok": True, "count": len(rows), "broken_id": None}


def list_audit(account_id: str | None = None, limit: int = 80) -> list[dict[str, Any]]:
    with read_conn() as conn:
        if account_id:
            rows = conn.execute("SELECT * FROM audit_logs WHERE account_id=? OR account_id IS NULL ORDER BY id DESC LIMIT ?", (account_id, limit)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["payload"] = json.loads(d.pop("payload_json") or "{}")
        except ValueError:
            d["payload"] = {}
        out.append(d)
    return out


def db_stats() -> dict[str, Any]:
    with read_conn() as conn:
        counts = {}
        for table in ["accounts", "orders", "fills", "lots", "brackets", "audit_logs", "fund_flow_daily", "minute_bars", "news_items", "research_reports", "factor_snapshots", "signals", "broker_account_snapshots", "broker_positions", "broker_orders", "broker_trades", "broker_connections", "ai_conversations", "ai_messages", "conditional_rules", "strategy_reports", "sim_accounts", "sim_positions", "sim_trades", "sim_pending_orders", "sim_equity", "sim_signals", "review_snapshots", "api_keys", "bridge_settings", "bridge_accounts", "bridge_idempotency", "api_audit"]:
            counts[table] = conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
    size = DB_PATH.stat().st_size if DB_PATH.exists() else 0
    return {"path": str(DB_PATH), "size_bytes": size, "engine": "SQLite", "journal_mode": "WAL", "schema_version": SCHEMA_VERSION, "counts": counts}
