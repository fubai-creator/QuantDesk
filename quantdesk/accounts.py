"""Account, order, execution and risk engine. PaperBroker is fully automated; live accounts are manual-confirmation ledgers only."""

from __future__ import annotations

import json
import math
import sqlite3
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from . import db
from .market import iso_now, now_cn

ACCOUNT_TYPE_LABEL = {"paper": "模拟演练（开发）", "manual_live": "实盘人工确认账本", "qmt_real": "券商实盘 · QMT"}
ORDER_STATUS_LABEL = {
    "pending_manual": "待人工提交/成交",
    "filled": "已成交",
    "partial": "部分成交",
    "canceled": "已撤单",
    "rejected": "已拒绝",
    "failed": "失败",
    "submitting": "提交中",
    "submitted": "已报",
    "pending_submit": "待报",
    "unknown": "状态待核",
}
SIDE_LABEL = {"buy": "买入", "sell": "卖出"}
SOURCE_LABEL = {
    "manual": "手动下单",
    "auto_entry": "自动入场",
    "auto_stop": "自动止损",
    "auto_target": "自动止盈",
    "auto_trailing": "移动止损",
    "broker_external": "券商外部委托",
    "broker_sync": "券商同步",
    "bridge_api": "开放 API 委托",
}


def _round(v: float | None, digits: int = 2) -> float | None:
    return None if v is None else round(float(v), digits)


def calc_fees(side: str, amount: float) -> dict[str, float]:
    commission = max(5.0, amount * 0.00025)
    transfer = amount * 0.00001
    stamp = amount * 0.0005 if side == "sell" else 0.0
    return {
        "commission": round(commission, 2),
        "transfer_fee": round(transfer, 2),
        "stamp_duty": round(stamp, 2),
        "total": round(commission + transfer + stamp, 2),
    }


def _lot_rule(symbol: str) -> tuple[int, int, str]:
    s = symbol.lower()
    if s.startswith("sh688"):
        return 200, 1, "科创板"
    if s.startswith("bj"):
        return 100, 100, "北交所"
    return 100, 100, "主板/创业板"


def _account_out(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    for k in ["auto_enabled", "auto_allow_risk_off", "auto_max_new_positions"]:
        d[k] = int(d.get(k) or 0)
    for k in ["auto_max_position_pct", "auto_risk_pct", "auto_trail_pct", "initial_cash", "cash", "realized_pnl"]:
        d[k] = float(d.get(k) or 0)
    d["auto_enabled"] = bool(d["auto_enabled"])
    d["auto_allow_risk_off"] = bool(d["auto_allow_risk_off"])
    d["account_type_label"] = ACCOUNT_TYPE_LABEL.get(d["account_type"], d["account_type"])
    try:
        d["meta"] = json.loads(d.get("meta_json") or "{}")
    except ValueError:
        d["meta"] = {}
    return d


def _audit(conn: sqlite3.Connection, event: str, account_id: str | None, payload: dict[str, Any]) -> None:
    db.audit(conn, event, account_id, payload)


def ensure_default_account(initial_cash: float | None = None) -> None:
    db.init_db()
    with db.write_conn() as conn:
        exists = conn.execute("SELECT id FROM accounts WHERE id='paper_main'").fetchone()
        if exists:
            return
        # Preserve a capital value already chosen in global strategy settings.
        cash = 100_000.0
        if initial_cash is not None:
            cash = float(initial_cash)
        now = iso_now()
        conn.execute(
            """INSERT INTO accounts(id,name,broker,account_type,account_no_masked,initial_cash,cash,created_at,updated_at,meta_json)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            ("paper_main", "主模拟账户", "QuantDesk PaperBroker", "paper", "", cash, cash, now, now, json.dumps({"seeded": True}, ensure_ascii=False)),
        )
        _audit(conn, "account.created", "paper_main", {"name": "主模拟账户", "type": "paper", "initial_cash": cash})


def _prices_from_market() -> dict[str, float]:
    try:
        from .service import get_service

        cache = get_service().cache or {}
        return {x["symbol"]: float(x["price"]) for x in cache.get("universe", []) if x.get("price") is not None}
    except Exception:  # noqa: BLE001
        return {}


def _position_rows(conn: sqlite3.Connection, account_id: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM lots WHERE account_id=? ORDER BY created_at ASC,id ASC", (account_id,)).fetchall()


def _bracket_rows(conn: sqlite3.Connection, account_id: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM brackets WHERE account_id=? AND status='active' ORDER BY created_at DESC", (account_id,)).fetchall()


def _qmt_public_meta(acc: dict[str, Any]) -> dict[str, Any]:
    meta = acc.get("meta") if isinstance(acc.get("meta"), dict) else {}
    q = meta.get("qmt") or {}
    return {
        "qmt_path": q.get("qmt_path") or "",
        "account_type": q.get("account_type") or "STOCK",
        "session_id": q.get("session_id"),
        "broker_account_masked": ("****" + str(q.get("account_id") or "")[-4:]) if q.get("account_id") else acc.get("account_no_masked", ""),
    }


def _qmt_snapshot(conn: sqlite3.Connection, acc: dict[str, Any], prices: dict[str, float], full: bool) -> dict[str, Any]:
    """Real-broker mirror snapshot: asset/positions come from QMT sync tables, never from local simulation lots."""

    aid = acc["id"]
    snap = conn.execute("SELECT * FROM broker_account_snapshots WHERE account_id=?", (aid,)).fetchone()
    conn_row = conn.execute("SELECT * FROM broker_connections WHERE account_id=?", (aid,)).fetchone()
    brackets = {b["symbol"]: dict(b) for b in _bracket_rows(conn, aid)}
    rows = conn.execute("SELECT * FROM broker_positions WHERE account_id=? ORDER BY market_value DESC", (aid,)).fetchall()
    positions: list[dict[str, Any]] = []
    market_value = 0.0
    cost_total = 0.0
    for pos in rows:
        sym = pos["symbol"]
        vol = int(pos["volume"] or 0)
        if vol <= 0:
            continue
        raw_pos = {}
        try:
            raw_pos = json.loads(pos["raw_json"] or "{}")
        except ValueError:
            pass
        last = prices.get(sym)
        if last is None:
            last = raw_pos.get("last_price") or (float(pos["market_value"]) / vol if vol else None)
        value = vol * float(last) if last is not None else float(pos["market_value"] or 0)
        cost = vol * float(pos["avg_price"] or 0)
        pnl = value - cost
        market_value += value
        cost_total += cost
        b = brackets.get(sym)
        positions.append(
            {
                "symbol": sym, "code": pos["code"], "name": pos["name"] or raw_pos.get("instrument_name") or sym,
                "shares": vol, "available_shares": int(pos["can_use_volume"] or 0), "today_bought": 0,
                "avg_cost": round(float(pos["avg_price"] or 0), 4), "last_price": _round(last, 3),
                "market_value": round(value, 2), "cost_value": round(cost, 2), "unrealized_pnl": round(pnl, 2),
                "unrealized_pnl_pct": round(pnl / cost * 100.0, 2) if cost and last is not None else None,
                "broker": "QMT", "real_position": True,
                "bracket": ({"stop_price": float(b["stop_price"]), "target_price": float(b["target_price"]), "initial_stop": float(b["initial_stop"]), "target_hit": bool(b["target_hit"]), "peak_price": float(b["peak_price"]), "trail_pct": float(b["trail_pct"]), "status": b["status"]} if b else None),
            }
        )
    orders = [dict(x) for x in conn.execute("SELECT * FROM orders WHERE account_id=? ORDER BY created_at DESC LIMIT 120", (aid,)).fetchall()]
    broker_order_map = {str(x["broker_order_id"]): dict(x) for x in conn.execute("SELECT * FROM broker_orders WHERE account_id=?", (aid,)).fetchall()}
    for o in orders:
        bo = broker_order_map.get(str(o.get("broker_order_id") or ""))
        o["status_label"] = (bo or {}).get("status_label") or ORDER_STATUS_LABEL.get(o["status"], o["status"])
        o["side_label"] = SIDE_LABEL.get(o["side"], o["side"])
        o["source_label"] = SOURCE_LABEL.get(o["source"], o["source"])
        if bo:
            o["broker_status_msg"] = bo.get("status_msg") or ""
            o["broker_sysid"] = bo.get("order_sysid") or ""
    fills = [dict(x) for x in conn.execute("SELECT * FROM fills WHERE account_id=? ORDER BY executed_at DESC LIMIT 120", (aid,)).fetchall()]
    for f in fills:
        f["side_label"] = SIDE_LABEL.get(f["side"], f["side"])
    broker_orders = [dict(x) for x in conn.execute("SELECT * FROM broker_orders WHERE account_id=? ORDER BY rowid DESC LIMIT 120", (aid,)).fetchall()]
    broker_trades = [dict(x) for x in conn.execute("SELECT * FROM broker_trades WHERE account_id=? ORDER BY rowid DESC LIMIT 120", (aid,)).fetchall()]
    if snap:
        cash = float(snap["cash"]); available_cash = float(snap["available_cash"]); frozen_cash = float(snap["frozen_cash"])
        equity = float(snap["total_asset"] or 0.0)
        if equity <= 0:
            equity = cash + market_value
        if market_value <= 0:
            market_value = float(snap["market_value"] or 0.0)
    else:
        cash = available_cash = frozen_cash = equity = 0.0
    initial = float(acc.get("initial_cash") or 0.0) or equity
    auto = {
        "enabled": bool(acc.get("auto_enabled")), "allow_risk_off": bool(acc.get("auto_allow_risk_off")),
        "max_new_positions": int(acc.get("auto_max_new_positions") or 2), "max_position_pct": float(acc.get("auto_max_position_pct") or 25.0),
        "risk_pct": float(acc.get("auto_risk_pct") or 1.0), "tp_mode": acc.get("auto_tp_mode") or "half", "trail_pct": float(acc.get("auto_trail_pct") or 5.0),
        "last_run": acc.get("auto_last_run"), "last_message": acc.get("auto_last_message") or "", "mode": "qmt_live",
    }
    out = {
        "id": aid, "name": acc["name"], "broker": acc["broker"], "account_type": "qmt_real", "account_type_label": ACCOUNT_TYPE_LABEL["qmt_real"],
        "account_no_masked": acc.get("account_no_masked", ""), "initial_cash": round(initial, 2), "cash": round(cash, 2), "available_cash": round(available_cash, 2), "frozen_cash": round(frozen_cash, 2),
        "market_value": round(market_value, 2), "holdings_cost": round(cost_total, 2), "equity": round(equity, 2),
        "total_pnl": round(equity - initial, 2), "total_return_pct": round((equity / initial - 1) * 100.0, 2) if initial else 0.0,
        "realized_pnl": 0.0, "positions": positions, "pending_orders": sum(1 for o in orders if o["status"] in {"pending_manual", "partial", "submitted", "submitting"}),
        "automation": auto, "created_at": acc.get("created_at"), "updated_at": acc.get("updated_at"), "is_simulated": False,
        "qmt": _qmt_public_meta(acc),
        "broker_sync": {"connected": bool(conn_row and conn_row["last_success_at"]), "last_success_at": conn_row["last_success_at"] if conn_row else None, "last_attempt_at": conn_row["last_attempt_at"] if conn_row else None, "last_error": conn_row["last_error"] if conn_row else "", "terminal_path": conn_row["terminal_path"] if conn_row else (_qmt_public_meta(acc).get("qmt_path") or ""), "fetched_at": snap["fetched_at"] if snap else None},
        "real_broker": True,
    }
    if full:
        out["orders"] = orders
        out["fills"] = fills
        out["broker_orders"] = broker_orders
        out["broker_trades"] = broker_trades
    return out


def account_snapshot(row: sqlite3.Row | dict[str, Any], prices: dict[str, float] | None = None, *, full: bool = True, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Compute live account snapshot from cash + tax lots."""

    acc = _account_out(row) if isinstance(row, sqlite3.Row) else dict(row)
    prices = prices if prices is not None else {}
    own_conn = conn is None
    conn = conn or db._connect()
    try:
        if acc.get("account_type") == "qmt_real":
            return _qmt_snapshot(conn, acc, prices, full)
        lots = _position_rows(conn, acc["id"])
        brackets = {b["symbol"]: dict(b) for b in _bracket_rows(conn, acc["id"])}
        today = now_cn().date().isoformat()
        grouped: dict[str, dict[str, Any]] = {}
        for lot in lots:
            p = grouped.setdefault(lot["symbol"], {"symbol": lot["symbol"], "name": lot["name"], "shares": 0, "cost": 0.0, "today_bought": 0})
            p["shares"] += int(lot["shares"])
            p["cost"] += int(lot["shares"]) * float(lot["unit_cost"])
            if lot["trade_date"] >= today:
                p["today_bought"] += int(lot["shares"])
        positions = []
        market_value = 0.0
        cost_total = 0.0
        for sym, p in grouped.items():
            price = prices.get(sym)
            value = p["shares"] * price if price is not None else p["cost"]
            pnl = value - p["cost"]
            market_value += value
            cost_total += p["cost"]
            b = brackets.get(sym)
            positions.append(
                {
                    "symbol": sym,
                    "code": sym[-6:],
                    "name": p["name"],
                    "shares": p["shares"],
                    "available_shares": max(0, p["shares"] - p["today_bought"]),
                    "today_bought": p["today_bought"],
                    "avg_cost": round(p["cost"] / p["shares"], 4) if p["shares"] else None,
                    "last_price": _round(price, 3),
                    "market_value": round(value, 2),
                    "cost_value": round(p["cost"], 2),
                    "unrealized_pnl": round(pnl, 2),
                    "unrealized_pnl_pct": round(pnl / p["cost"] * 100, 2) if p["cost"] and price is not None else None,
                    "bracket": (
                        {
                            "stop_price": float(b["stop_price"]),
                            "target_price": float(b["target_price"]),
                            "initial_stop": float(b["initial_stop"]),
                            "target_hit": bool(b["target_hit"]),
                            "peak_price": float(b["peak_price"]),
                            "trail_pct": float(b["trail_pct"]),
                            "status": b["status"],
                        }
                        if b
                        else None
                    ),
                }
            )
        orders = [dict(x) for x in conn.execute("SELECT * FROM orders WHERE account_id=? ORDER BY created_at DESC LIMIT ?", (acc["id"], 120)).fetchall()]
        for o in orders:
            o["status_label"] = ORDER_STATUS_LABEL.get(o["status"], o["status"])
            o["side_label"] = SIDE_LABEL.get(o["side"], o["side"])
            o["source_label"] = SOURCE_LABEL.get(o["source"], o["source"])
        fills = [dict(x) for x in conn.execute("SELECT * FROM fills WHERE account_id=? ORDER BY executed_at DESC LIMIT ?", (acc["id"], 120)).fetchall()]
        for f in fills:
            f["side_label"] = SIDE_LABEL.get(f["side"], f["side"])
        cash = float(acc["cash"])
        equity = cash + market_value
        initial = float(acc["initial_cash"])
        out = {
            "id": acc["id"],
            "name": acc["name"],
            "broker": acc["broker"],
            "account_type": acc["account_type"],
            "account_type_label": acc["account_type_label"],
            "account_no_masked": acc.get("account_no_masked", ""),
            "initial_cash": round(initial, 2),
            "cash": round(cash, 2),
            "market_value": round(market_value, 2),
            "holdings_cost": round(cost_total, 2),
            "equity": round(equity, 2),
            "total_pnl": round(equity - initial, 2),
            "total_return_pct": round((equity / initial - 1) * 100, 2) if initial else 0.0,
            "realized_pnl": round(float(acc.get("realized_pnl") or 0), 2),
            "positions": positions,
            "pending_orders": sum(1 for o in orders if o["status"] == "pending_manual"),
            "automation": {
                "enabled": bool(acc.get("auto_enabled")),
                "allow_risk_off": bool(acc.get("auto_allow_risk_off")),
                "max_new_positions": int(acc.get("auto_max_new_positions") or 2),
                "max_position_pct": float(acc.get("auto_max_position_pct") or 25.0),
                "risk_pct": float(acc.get("auto_risk_pct") or 1.0),
                "tp_mode": acc.get("auto_tp_mode") or "half",
                "trail_pct": float(acc.get("auto_trail_pct") or 5.0),
                "last_run": acc.get("auto_last_run"),
                "last_message": acc.get("auto_last_message") or "",
                "mode": "full_auto_paper" if acc["account_type"] == "paper" else ("pending_manual" if acc["account_type"] == "manual_live" else "disabled"),
            },
            "created_at": acc.get("created_at"),
            "updated_at": acc.get("updated_at"),
            "is_simulated": acc["account_type"] == "paper",
        }
        if full:
            out["orders"] = orders
            out["fills"] = fills
        return out
    finally:
        if own_conn:
            conn.close()


def list_accounts(prices: dict[str, float] | None = None, *, full: bool = True) -> list[dict[str, Any]]:
    prices = prices if prices is not None else _prices_from_market()
    with db.read_conn() as conn:
        rows = conn.execute("SELECT * FROM accounts ORDER BY CASE account_type WHEN 'qmt_real' THEN 0 WHEN 'manual_live' THEN 1 ELSE 2 END, created_at ASC").fetchall()
        return [account_snapshot(r, prices, full=full, conn=conn) for r in rows]


def get_account(account_id: str, prices: dict[str, float] | None = None) -> dict[str, Any]:
    prices = prices if prices is not None else _prices_from_market()
    with db.read_conn() as conn:
        row = conn.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
        if not row:
            raise KeyError("账户不存在")
        return account_snapshot(row, prices, full=True, conn=conn)


def _get_row(conn: sqlite3.Connection, account_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
    if not row:
        raise KeyError("账户不存在")
    return row


def create_account(payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload.get("name") or "").strip()
    if not name or len(name) > 30:
        raise ValueError("账户名称需为 1–30 个字")
    typ = str(payload.get("account_type") or "paper")
    if typ not in {"paper", "manual_live", "qmt_real"}:
        raise ValueError("账户类型仅支持 QMT 实盘或券商实盘人工确认账本")
    try:
        initial = float(payload.get("initial_cash") or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError("初始资金格式错误") from exc
    if typ == "qmt_real":
        if not (0 <= initial <= 1_000_000_000):
            raise ValueError("初始资金格式错误")
    elif not (1_000 <= initial <= 1_000_000_000):
        raise ValueError("初始资金需在 1,000–1,000,000,000 元之间")
    broker = str(payload.get("broker") or "").strip()[:40]
    if typ == "paper":
        broker = broker or "QuantDesk PaperBroker"
    elif not broker:
        raise ValueError("实盘账户请填写券商名称")
    raw_no = str(payload.get("account_no") or "").strip()
    masked = ("****" + raw_no[-4:]) if len(raw_no) >= 4 else ""
    meta: dict[str, Any] = {"source": "user_created"}
    if typ == "qmt_real":
        qmt_path = str(payload.get("qmt_path") or "").strip()
        raw_account = raw_no or str(payload.get("account_id") or "").strip()
        qtype = str(payload.get("qmt_account_type") or "STOCK").upper()
        if not qmt_path:
            raise ValueError("请填写 QMT/miniQMT 的 userdata_mini 终端目录")
        p = Path(qmt_path).expanduser()
        if not p.is_dir():
            raise ValueError(f"未找到 QMT 终端目录：{qmt_path}。请先向券商申请并登录 QMT/miniQMT，填写其 userdata_mini 路径。")
        if not raw_account.isdigit() or len(raw_account) < 4:
            raise ValueError("请填写券商资金账号（纯数字）")
        if qtype not in {"STOCK", "CREDIT"}:
            raise ValueError("QMT 账户类型仅支持 STOCK（普通）或 CREDIT（信用）")
        masked = "****" + raw_account[-4:]
        raw_no = raw_account
        try:
            session_id = int(payload.get("session_id") or int(time.time()) % 1_000_000_000 + 100000)
        except (TypeError, ValueError) as exc:
            raise ValueError("session_id 应为整数") from exc
        meta["qmt"] = {"account_id": raw_account, "qmt_path": str(p.resolve()), "account_type": qtype, "session_id": session_id}
        initial = 0.0  # real asset baseline is set from first successful broker sync
    account_id = ("qmt_" if typ == "qmt_real" else "acc_") + uuid.uuid4().hex[:8]
    now = iso_now()
    with db.write_conn() as conn:
        conn.execute(
            """INSERT INTO accounts(id,name,broker,account_type,account_no_masked,initial_cash,cash,created_at,updated_at,meta_json)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (account_id, name, broker[:40], typ, masked, initial, initial, now, now, json.dumps(meta, ensure_ascii=False)),
        )
        _audit(conn, "account.created", account_id, {"name": name, "type": typ, "broker": broker, "initial_cash": initial, "account_no_masked": masked})
    return get_account(account_id)


def reset_paper_account(account_id: str, cash: float | None = None) -> dict[str, Any]:
    with db.write_conn() as conn:
        row = _get_row(conn, account_id)
        if row["account_type"] != "paper":
            raise ValueError("只有模拟账户可以重置；实盘人工账本不会自动清空")
        initial = float(row["initial_cash"])
        if cash is not None:
            initial = float(cash)
            if not (1_000 <= initial <= 1_000_000_000):
                raise ValueError("重置资金需在 1,000–1,000,000,000 元之间")
        for table in ["fills", "orders", "lots", "brackets"]:
            conn.execute(f"DELETE FROM {table} WHERE account_id=?", (account_id,))
        now = iso_now()
        conn.execute(
            "UPDATE accounts SET initial_cash=?,cash=?, realized_pnl=0, auto_enabled=0, auto_last_run=NULL, auto_last_message='', updated_at=? WHERE id=?",
            (initial, initial, now, account_id),
        )
        _audit(conn, "account.reset", account_id, {"initial_cash": initial, "previous_cash": row["cash"], "auto_enabled": False})
    return get_account(account_id)


def update_automation(account_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    with db.write_conn() as conn:
        row = _get_row(conn, account_id)
        if row["account_type"] not in {"paper", "manual_live"}:
            raise ValueError("该账户类型不支持自动规则")
        enabled = bool(payload.get("enabled", row["auto_enabled"]))
        allow = bool(payload.get("allow_risk_off", row["auto_allow_risk_off"]))
        try:
            max_new = int(payload.get("max_new_positions", row["auto_max_new_positions"]))
            max_pos = float(payload.get("max_position_pct", row["auto_max_position_pct"]))
            risk_pct = float(payload.get("risk_pct", row["auto_risk_pct"]))
            trail = float(payload.get("trail_pct", row["auto_trail_pct"]))
        except (TypeError, ValueError) as exc:
            raise ValueError("自动交易参数格式错误") from exc
        tp = str(payload.get("tp_mode", row["auto_tp_mode"]))
        if not (1 <= max_new <= 10):
            raise ValueError("最多新开仓需在 1–10 只之间")
        if not (5 <= max_pos <= 100):
            raise ValueError("自动单票上限需在 5%–100% 之间")
        if not (0.1 <= risk_pct <= 5):
            raise ValueError("自动单笔风险需在 0.1%–5% 之间")
        if not (1 <= trail <= 20):
            raise ValueError("移动止损回撤需在 1%–20% 之间")
        if tp not in {"half", "all"}:
            raise ValueError("止盈模式仅支持 half / all")
        msg = "自动规则已启用；实盘人工账户将只生成待办订单，由本人在券商官方 App 提交后回填成交。" if enabled and row["account_type"] == "manual_live" else ("自动规则已启用。" if enabled else "自动规则已停用。")
        conn.execute(
            """UPDATE accounts SET auto_enabled=?,auto_allow_risk_off=?,auto_max_new_positions=?,auto_max_position_pct=?,auto_risk_pct=?,auto_tp_mode=?,auto_trail_pct=?,auto_last_message=?,updated_at=? WHERE id=?""",
            (int(enabled), int(allow), max_new, max_pos, risk_pct, tp, trail, msg, iso_now(), account_id),
        )
        _audit(
            conn,
            "automation.config",
            account_id,
            {"enabled": enabled, "allow_risk_off": allow, "max_new_positions": max_new, "max_position_pct": max_pos, "risk_pct": risk_pct, "tp_mode": tp, "trail_pct": trail, "account_type": row["account_type"]},
        )
    return get_account(account_id)


def _pending_buy_reserve(conn: sqlite3.Connection, account_id: str) -> tuple[float, int]:
    rows = conn.execute("SELECT price,shares FROM orders WHERE account_id=? AND side='buy' AND status='pending_manual'", (account_id,)).fetchall()
    amount = 0.0
    shares = 0
    for r in rows:
        amt = float(r["price"]) * int(r["shares"])
        amount += amt + calc_fees("buy", amt)["total"]
        shares += int(r["shares"])
    return amount, shares


def _pending_sell_reserve(conn: sqlite3.Connection, account_id: str, symbol: str) -> int:
    row = conn.execute("SELECT COALESCE(SUM(shares),0) AS n FROM orders WHERE account_id=? AND symbol=? AND side='sell' AND status='pending_manual'", (account_id, symbol)).fetchone()
    return int(row["n"] or 0)


def _eligible_shares(conn: sqlite3.Connection, account_id: str, symbol: str, trade_date: str) -> int:
    row = conn.execute("SELECT COALESCE(SUM(shares),0) AS n FROM lots WHERE account_id=? AND symbol=? AND trade_date<?", (account_id, symbol, trade_date)).fetchone()
    return int(row["n"] or 0)


def _risk_check_buy(conn: sqlite3.Connection, row: sqlite3.Row, symbol: str, shares: int, price: float, prices: dict[str, float] | None = None) -> dict[str, Any]:
    """Fail-closed pre-trade checks for manual and automatic buys."""

    amount = shares * price
    max_pct = float(row["auto_max_position_pct"] or 25.0)
    prices = prices if prices is not None else _prices_from_market()
    lots = _position_rows(conn, row["id"])
    cost_existing = 0.0
    existing_value = 0.0
    for l in lots:
        cost_existing += int(l["shares"]) * float(l["unit_cost"])
        existing_value += int(l["shares"]) * float(prices.get(l["symbol"], l["unit_cost"]))
    equity = float(row["cash"]) + existing_value
    symbol_existing = sum(int(l["shares"]) for l in lots if l["symbol"] == symbol)
    symbol_existing_value = symbol_existing * float(prices.get(symbol, price))
    pending_reserve, _ = _pending_buy_reserve(conn, row["id"])
    available_cash = max(0.0, float(row["cash"]) - pending_reserve)
    estimated_fee = calc_fees("buy", amount)["total"]
    if amount + estimated_fee > available_cash + 0.005:
        raise ValueError(f"可用资金不足：需约 ¥{amount + estimated_fee:,.2f}，可用 ¥{available_cash:,.2f}")
    max_value = equity * max_pct / 100.0
    if symbol_existing_value + amount > max_value + 0.01:
        raise ValueError(f"超过账户单票风险上限 {max_pct:.0f}%：成交后该票约 ¥{symbol_existing_value + amount:,.0f}，上限约 ¥{max_value:,.0f}。可在自动规则中调整上限。")
    return {"amount": round(amount, 2), "estimated_fee": estimated_fee, "equity": round(equity, 2), "max_position_value": round(max_value, 2), "available_cash": round(available_cash, 2)}


def _insert_order(conn: sqlite3.Connection, **kw: Any) -> str:
    order_id = kw.get("id") or ("ord_" + uuid.uuid4().hex[:12])
    now = iso_now()
    conn.execute(
        """INSERT INTO orders(id,account_id,symbol,name,side,order_type,price,shares,filled_shares,filled_price,status,source,reason,plan_json,risk_json,created_at,updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            order_id, kw["account_id"], kw["symbol"], kw["name"], kw["side"], kw.get("order_type", "LIMIT"), kw["price"], kw["shares"],
            kw.get("filled_shares", 0), kw.get("filled_price"), kw["status"], kw.get("source", "manual"), kw.get("reason", ""),
            json.dumps(kw.get("plan") or {}, ensure_ascii=False, default=str), json.dumps(kw.get("risk") or {}, ensure_ascii=False, default=str), now, now,
        ),
    )
    return order_id


def _consume_lots(conn: sqlite3.Connection, account_id: str, symbol: str, shares: int, trade_date: str) -> float:
    lots = conn.execute("SELECT * FROM lots WHERE account_id=? AND symbol=? AND trade_date<? ORDER BY trade_date ASC,created_at ASC,id ASC", (account_id, symbol, trade_date)).fetchall()
    remaining = shares
    cost_removed = 0.0
    for lot in lots:
        if remaining <= 0:
            break
        take = min(remaining, int(lot["shares"]))
        cost_removed += take * float(lot["unit_cost"])
        left = int(lot["shares"]) - take
        if left == 0:
            conn.execute("DELETE FROM lots WHERE id=?", (lot["id"],))
        else:
            conn.execute("UPDATE lots SET shares=? WHERE id=?", (left, lot["id"]))
        remaining -= take
    if remaining > 0:
        raise ValueError("可卖持仓发生变化，请刷新后重试")
    return cost_removed


def _execute_buy(conn: sqlite3.Connection, account_id: str, order_id: str, symbol: str, name: str, shares: int, price: float, trade_date: str) -> dict[str, Any]:
    row = _get_row(conn, account_id)
    amount = round(shares * price, 2)
    fee = calc_fees("buy", amount)
    total_cost = round(amount + fee["total"], 2)
    if total_cost > float(row["cash"]) + 0.005:
        raise ValueError("可用资金不足")
    unit_cost = total_cost / shares
    now = iso_now()
    conn.execute(
        "INSERT INTO lots(id,account_id,symbol,name,trade_date,shares,unit_cost,order_id,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        ("lot_" + uuid.uuid4().hex[:12], account_id, symbol, name, trade_date, shares, unit_cost, order_id, now),
    )
    conn.execute("UPDATE accounts SET cash=cash-?,updated_at=? WHERE id=?", (total_cost, now, account_id))
    fill_id = "fill_" + uuid.uuid4().hex[:12]
    conn.execute(
        "INSERT INTO fills(id,order_id,account_id,symbol,side,price,shares,amount,commission,transfer_fee,stamp_duty,total_fee,realized_pnl,trade_date,executed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (fill_id, order_id, account_id, symbol, "buy", price, shares, amount, fee["commission"], fee["transfer_fee"], fee["stamp_duty"], fee["total"], None, trade_date, now),
    )
    conn.execute("UPDATE orders SET filled_shares=?,filled_price=?,status='filled',filled_at=?,updated_at=? WHERE id=?", (shares, price, now, now, order_id))
    return {"fill_id": fill_id, "amount": amount, "fee": fee, "total_cost": total_cost, "unit_cost": round(unit_cost, 6)}


def _execute_sell(conn: sqlite3.Connection, account_id: str, order_id: str, symbol: str, shares: int, price: float, trade_date: str) -> dict[str, Any]:
    available = _eligible_shares(conn, account_id, symbol, trade_date)
    if shares > available:
        raise ValueError(f"T+1 可卖数量不足：当前可卖 {available} 股（当日买入不可卖）")
    amount = round(shares * price, 2)
    fee = calc_fees("sell", amount)
    cost_removed = _consume_lots(conn, account_id, symbol, shares, trade_date)
    proceeds = round(amount - fee["total"], 2)
    realized = round(proceeds - cost_removed, 2)
    now = iso_now()
    conn.execute("UPDATE accounts SET cash=cash+?,realized_pnl=realized_pnl+?,updated_at=? WHERE id=?", (proceeds, realized, now, account_id))
    fill_id = "fill_" + uuid.uuid4().hex[:12]
    conn.execute(
        "INSERT INTO fills(id,order_id,account_id,symbol,side,price,shares,amount,commission,transfer_fee,stamp_duty,total_fee,realized_pnl,trade_date,executed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (fill_id, order_id, account_id, symbol, "sell", price, shares, amount, fee["commission"], fee["transfer_fee"], fee["stamp_duty"], fee["total"], realized, trade_date, now),
    )
    conn.execute("UPDATE orders SET filled_shares=?,filled_price=?,status='filled',filled_at=?,updated_at=? WHERE id=?", (shares, price, now, now, order_id))
    return {"fill_id": fill_id, "amount": amount, "fee": fee, "proceeds": proceeds, "realized_pnl": realized, "cost_removed": round(cost_removed, 2)}


def _create_bracket_if_needed(conn: sqlite3.Connection, account_id: str, symbol: str, entry_order_id: str, entry_price: float, plan: dict[str, Any], trail_pct: float) -> str | None:
    stop = plan.get("stop_loss")
    target = plan.get("target_price")
    if stop is None or target is None:
        return None
    existing = conn.execute("SELECT id FROM brackets WHERE account_id=? AND symbol=? AND status='active'", (account_id, symbol)).fetchone()
    if existing:
        return existing["id"]
    bid = "brk_" + uuid.uuid4().hex[:12]
    now = iso_now()
    conn.execute(
        "INSERT INTO brackets(id,account_id,symbol,entry_order_id,entry_price,stop_price,initial_stop,target_price,target_hit,peak_price,trail_pct,status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (bid, account_id, symbol, entry_order_id, entry_price, float(stop), float(stop), float(target), 0, entry_price, trail_pct, "active", now, now),
    )
    return bid


def _update_bracket_after_sell(conn: sqlite3.Connection, account_id: str, symbol: str, source: str) -> None:
    br = conn.execute("SELECT * FROM brackets WHERE account_id=? AND symbol=? AND status='active'", (account_id, symbol)).fetchone()
    if not br:
        return
    remaining = int(conn.execute("SELECT COALESCE(SUM(shares),0) AS n FROM lots WHERE account_id=? AND symbol=?", (account_id, symbol)).fetchone()["n"] or 0)
    now = iso_now()
    if remaining <= 0:
        conn.execute("UPDATE brackets SET status='closed',updated_at=? WHERE id=?", (now, br["id"]))
    elif source == "auto_target":
        new_stop = max(float(br["stop_price"]), float(br["entry_price"]) * 1.003)
        conn.execute("UPDATE brackets SET target_hit=1,stop_price=?,updated_at=? WHERE id=?", (round(new_stop, 2), now, br["id"]))


def place_order(
    account_id: str,
    *,
    symbol: str,
    name: str,
    side: str,
    shares: int,
    price: float,
    order_type: str = "LIMIT",
    source: str = "manual",
    reason: str = "",
    plan: dict[str, Any] | None = None,
    trade_date: str | None = None,
) -> dict[str, Any]:
    """Submit an order. Paper accounts fill immediately; manual_live accounts create pending orders only."""

    symbol = symbol.lower()
    side = side.lower()
    if side not in {"buy", "sell"}:
        raise ValueError("方向仅支持 buy / sell")
    if not isinstance(shares, int) or shares <= 0 or shares > 10_000_000:
        raise ValueError("股数必须为正整数且不超过一千万股")
    price = round(float(price), 3)
    if price <= 0 or price > 1_000_000:
        raise ValueError("委托价必须为正数")
    trade_date = trade_date or now_cn().date().isoformat()
    db.init_db()
    with db.write_conn() as conn:
        row = _get_row(conn, account_id)
        if row["account_type"] == "qmt_real":
            raise ValueError("QMT 实盘账户必须通过官方 QMT 网关提交真实委托，不能走本地撮合；请使用券商同步/下单接口。")
        is_paper = row["account_type"] == "paper"
        amount = round(shares * price, 2)
        if side == "buy":
            min_lot, step, board = _lot_rule(symbol)
            if shares < min_lot or (step > 1 and shares % step != 0):
                raise ValueError(f"{board} 买入要求至少 {min_lot} 股" + ("，且为 100 股整数倍" if step == 100 else "，之后可按 1 股递增"))
            risk = _risk_check_buy(conn, row, symbol, shares, price)
        else:
            risk = {"amount": amount}
            eligible = _eligible_shares(conn, account_id, symbol, trade_date)
            reserved = _pending_sell_reserve(conn, account_id, symbol) if not is_paper else 0
            if shares > eligible - reserved:
                raise ValueError(f"可卖数量不足：当前可卖 {max(0, eligible - reserved)} 股（T+1 当日买入不可卖）")
        reason = (reason or "").strip()[:500]
        if is_paper:
            order_id = _insert_order(conn, account_id=account_id, symbol=symbol, name=name, side=side, order_type=order_type, price=price, shares=shares, status="filled", filled_shares=shares, filled_price=price, source=source, reason=reason, plan=plan, risk=risk)
            if side == "buy":
                result = _execute_buy(conn, account_id, order_id, symbol, name, shares, price, trade_date)
                bracket_id = _create_bracket_if_needed(conn, account_id, symbol, order_id, price, plan or {}, float(row["auto_trail_pct"] or 5.0)) if source == "auto_entry" else None
            else:
                result = _execute_sell(conn, account_id, order_id, symbol, shares, price, trade_date)
                _update_bracket_after_sell(conn, account_id, symbol, source)
                bracket_id = None
            status = "filled"
            _audit(conn, "order.filled", account_id, {"order_id": order_id, "symbol": symbol, "side": side, "shares": shares, "price": price, "source": source, "amount": amount, "fee": result["fee"]["total"], "bracket_id": bracket_id, "mode": "paper"})
        else:
            order_id = _insert_order(conn, account_id=account_id, symbol=symbol, name=name, side=side, order_type=order_type, price=price, shares=shares, status="pending_manual", filled_shares=0, filled_price=None, source=source, reason=reason, plan=plan, risk=risk)
            result = {"pending": True}
            status = "pending_manual"
            _audit(conn, "order.pending_manual", account_id, {"order_id": order_id, "symbol": symbol, "side": side, "shares": shares, "price": price, "source": source, "amount": amount, "mode": "manual_live"})
    return {"order_id": order_id, "status": status, "result": result, "account": get_account(account_id)}


def confirm_manual_fill(order_id: str, *, fill_price: float | None = None, fill_shares: int | None = None, note: str = "") -> dict[str, Any]:
    """User confirms a real-world fill in the official broker App; then the manual ledger is updated."""

    with db.write_conn() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if not order:
            raise KeyError("订单不存在")
        if order["status"] not in {"pending_manual", "partial"}:
            raise ValueError("只有待人工确认订单可以回填成交")
        row = _get_row(conn, order["account_id"])
        if row["account_type"] != "manual_live":
            raise ValueError("只有实盘人工确认账户使用人工回填；模拟账户会自动撮合")
        price = round(float(fill_price if fill_price is not None else order["price"]), 3)
        if price <= 0:
            raise ValueError("成交价必须为正数")
        remaining = int(order["shares"]) - int(order["filled_shares"])
        shares = int(fill_shares if fill_shares is not None else remaining)
        if shares <= 0 or shares > remaining:
            raise ValueError(f"本次成交股数需在 1–{remaining} 之间")
        trade_date = now_cn().date().isoformat()
        if order["side"] == "buy":
            # Real-world fills may be partial/odd lots; only the actual reported fill is booked.
            result = _execute_buy_partial(conn, order, shares, price, trade_date)
            plan = json.loads(order["plan_json"] or "{}")
            if order["source"] == "auto_entry" and plan:
                _create_bracket_if_needed(conn, row["id"], order["symbol"], order_id, price, plan, float(row["auto_trail_pct"] or 5.0))
        else:
            result = _execute_sell(conn, row["id"], order_id, order["symbol"], shares, price, trade_date)
            _update_bracket_after_sell(conn, row["id"], order["symbol"], order["source"])
        new_filled = int(order["filled_shares"]) + shares
        status = "filled" if new_filled >= int(order["shares"]) else "partial"
        new_price_avg = round((float(order["filled_price"] or 0) * int(order["filled_shares"]) + price * shares) / new_filled, 4)
        now = iso_now()
        conn.execute("UPDATE orders SET filled_shares=?,filled_price=?,status=?,filled_at=CASE WHEN ?='filled' THEN ? ELSE filled_at END,updated_at=? WHERE id=?", (new_filled, new_price_avg, status, status, now, now, order_id))
        _audit(conn, "order.manual_fill_confirmed", row["id"], {"order_id": order_id, "symbol": order["symbol"], "side": order["side"], "shares": shares, "price": price, "status": status, "note": note[:200], "result": result})
    return {"order_id": order_id, "status": status, "result": result, "account": get_account(row["id"])}


def _execute_buy_partial(conn: sqlite3.Connection, order: sqlite3.Row, shares: int, price: float, trade_date: str) -> dict[str, Any]:
    account_id = order["account_id"]
    amount = round(shares * price, 2)
    fee = calc_fees("buy", amount)
    total_cost = round(amount + fee["total"], 2)
    row = _get_row(conn, account_id)
    if total_cost > float(row["cash"]) + 0.005:
        raise ValueError("可用资金不足（人工回填）")
    now = iso_now()
    conn.execute("INSERT INTO lots(id,account_id,symbol,name,trade_date,shares,unit_cost,order_id,created_at) VALUES (?,?,?,?,?,?,?,?,?)", ("lot_" + uuid.uuid4().hex[:12], account_id, order["symbol"], order["name"], trade_date, shares, total_cost / shares, order["id"], now))
    conn.execute("UPDATE accounts SET cash=cash-?,updated_at=? WHERE id=?", (total_cost, now, account_id))
    fill_id = "fill_" + uuid.uuid4().hex[:12]
    conn.execute("INSERT INTO fills(id,order_id,account_id,symbol,side,price,shares,amount,commission,transfer_fee,stamp_duty,total_fee,realized_pnl,trade_date,executed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (fill_id, order["id"], account_id, order["symbol"], "buy", price, shares, amount, fee["commission"], fee["transfer_fee"], fee["stamp_duty"], fee["total"], None, trade_date, now))
    return {"fill_id": fill_id, "amount": amount, "fee": fee, "total_cost": total_cost}


def cancel_order(order_id: str, reason: str = "用户撤单") -> dict[str, Any]:
    with db.write_conn() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if not order:
            raise KeyError("订单不存在")
        if order["status"] not in {"pending_manual", "partial"}:
            raise ValueError("只有待人工确认订单可以撤单/作废")
        # A partially filled manual order is closed for the unfilled remainder.
        conn.execute("UPDATE orders SET status='canceled',error=?,updated_at=? WHERE id=?", (reason[:200], iso_now(), order_id))
        _audit(conn, "order.canceled", order["account_id"], {"order_id": order_id, "symbol": order["symbol"], "side": order["side"], "unfilled": int(order["shares"]) - int(order["filled_shares"]), "reason": reason})
    return {"order_id": order_id, "status": "canceled", "account": get_account(order["account_id"])}


def list_active_brackets(account_id: str) -> list[dict[str, Any]]:
    with db.read_conn() as conn:
        return [dict(x) for x in conn.execute("SELECT * FROM brackets WHERE account_id=? AND status='active' ORDER BY created_at ASC", (account_id,)).fetchall()]


def update_bracket(account_id: str, symbol: str, *, stop_price: float | None = None, peak_price: float | None = None, target_hit: int | None = None) -> None:
    with db.write_conn() as conn:
        br = conn.execute("SELECT * FROM brackets WHERE account_id=? AND symbol=? AND status='active'", (account_id, symbol)).fetchone()
        if not br:
            return
        conn.execute(
            "UPDATE brackets SET stop_price=?,peak_price=?,target_hit=?,updated_at=? WHERE id=?",
            (float(stop_price if stop_price is not None else br["stop_price"]), float(peak_price if peak_price is not None else br["peak_price"]), int(target_hit if target_hit is not None else br["target_hit"]), iso_now(), br["id"]),
        )


def close_bracket(account_id: str, symbol: str, status: str = "closed") -> None:
    with db.write_conn() as conn:
        conn.execute("UPDATE brackets SET status=?,updated_at=? WHERE account_id=? AND symbol=? AND status='active'", (status, iso_now(), account_id, symbol))


def set_automation_message(account_id: str, message: str, *, last_run: str | None = None) -> None:
    with db.write_conn() as conn:
        conn.execute("UPDATE accounts SET auto_last_run=COALESCE(?,auto_last_run),auto_last_message=?,updated_at=? WHERE id=?", (last_run, message[:1000], iso_now(), account_id))
