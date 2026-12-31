"""Real-broker account sync and order routing through the official QMT/xtquant gateway."""

from __future__ import annotations

import json
import logging
import math
import threading
import time
from typing import Any

from . import accounts as acct
from . import db
from .broker_qmt import ORDER_STATUS_LABEL_QMT, QMT_TO_LOCAL_STATUS, QmtClient, QmtError, epoch_to_iso, from_qmt_code, probe_qmt_connection
from .market import iso_now

LOG = logging.getLogger("quantdesk.broker")

# One live xtquant session per QMT account at a time.  A fresh session id is reused across
# sync/order/cancel calls for the same account; overlapping XtQuantTrader sessions can fight
# over the same account/session.  RLock is required because order/cancel call sync internally.
_QMT_ACCOUNT_LOCKS: dict[str, threading.RLock] = {}
_QMT_ACCOUNT_LOCKS_GUARD = threading.Lock()


def _qmt_account_lock(account_id: str) -> threading.RLock:
    with _QMT_ACCOUNT_LOCKS_GUARD:
        lock = _QMT_ACCOUNT_LOCKS.get(account_id)
        if lock is None:
            lock = threading.RLock()
            _QMT_ACCOUNT_LOCKS[account_id] = lock
        return lock


def _load_qmt_account(account_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    with db.read_conn() as conn:
        row = conn.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
    if not row:
        raise ValueError("账户不存在")
    acc = acct._account_out(row)
    if acc["account_type"] != "qmt_real":
        raise ValueError("该账户不是 QMT 实盘账户")
    cfg = (acc.get("meta") or {}).get("qmt") or {}
    if not cfg.get("account_id") or not cfg.get("qmt_path"):
        raise ValueError("QMT 实盘账户配置缺失，请重新创建并填写资金账号与终端目录")
    return acc, cfg


def _record_connection(account_id: str, *, ok: bool, error: str = "", path: str = "", latency_ms: float | None = None, attempted_at: str | None = None) -> None:
    now = attempted_at or iso_now()
    with db.write_conn() as conn:
        old = conn.execute("SELECT * FROM broker_connections WHERE account_id=?", (account_id,)).fetchone()
        if old:
            conn.execute(
                "UPDATE broker_connections SET last_attempt_at=?, last_success_at=?, last_error=?, terminal_path=?, latency_ms=? WHERE account_id=?",
                (now, now if ok else old["last_success_at"], "" if ok else error[:500], path, latency_ms, account_id),
            )
        else:
            conn.execute(
                "INSERT INTO broker_connections(account_id,last_attempt_at,last_success_at,last_error,terminal_path,latency_ms) VALUES (?,?,?,?,?,?)",
                (account_id, now, now if ok else None, "" if ok else error[:500], path, latency_ms),
            )
        if ok:
            db.audit(conn, "broker.sync", account_id, {"broker": "QMT", "latency_ms": latency_ms})
        else:
            db.audit(conn, "broker.sync_failed", account_id, {"broker": "QMT", "error": error[:300]})


def _persist_sync(account_id: str, row: dict[str, Any], asset: dict[str, Any], raw_positions: list[dict[str, Any]], raw_orders: list[dict[str, Any]], raw_trades: list[dict[str, Any]], latency_ms: float) -> None:
    now = iso_now()
    # ---- normalize broker objects ----
    positions: list[dict[str, Any]] = []
    for p in raw_positions:
        sym = from_qmt_code(p.get("stock_code") or "")
        vol = int(p.get("volume") or 0)
        if vol <= 0 or not sym:
            continue
        raw = {k: p.get(k) for k in p}
        positions.append(
            {"symbol": sym, "code": sym[-6:], "name": str(p.get("instrument_name") or "").strip() or sym, "volume": vol, "can_use_volume": int(p.get("can_use_volume") or 0), "frozen_volume": int(p.get("frozen_volume") or 0), "avg_price": float(p.get("avg_price") or 0), "market_value": float(p.get("market_value") or 0), "open_price": float(p.get("open_price") or 0) or None, "raw": raw}
        )
    orders: list[dict[str, Any]] = []
    for o in raw_orders:
        sym = from_qmt_code(o.get("stock_code") or "")
        oid = str(o.get("order_id") if o.get("order_id") is not None else o.get("order_sysid") or "")
        if not oid:
            continue
        otype = o.get("order_type")
        side = "buy" if otype == 23 else ("sell" if otype == 24 else ("buy" if o.get("direction") in {23, "buy"} else "sell"))
        status = int(o.get("order_status") if o.get("order_status") is not None else 255)
        orders.append(
            {"broker_order_id": oid, "symbol": sym, "side": side, "order_volume": int(o.get("order_volume") or 0), "traded_volume": int(o.get("traded_volume") or 0), "price": float(o.get("price") or 0), "traded_price": float(o.get("traded_price") or 0), "order_status": status, "status_label": ORDER_STATUS_LABEL_QMT.get(status, f"状态{status}"), "status_msg": str(o.get("status_msg") or ""), "order_remark": str(o.get("order_remark") or ""), "order_sysid": str(o.get("order_sysid") or ""), "order_time": o.get("order_time"), "instrument_name": str(o.get("instrument_name") or "").strip(), "raw": {k: o.get(k) for k in o}}
        )
    trades: list[dict[str, Any]] = []
    for t in raw_trades:
        sym = from_qmt_code(t.get("stock_code") or "")
        tid = str(t.get("traded_id") if t.get("traded_id") is not None else f"{t.get('order_id')}_{t.get('traded_time')}_{t.get('traded_volume')}")
        side = "buy" if t.get("order_type") == 23 else ("sell" if t.get("order_type") == 24 else ("buy" if t.get("direction") in {23, "buy"} else "sell"))
        trades.append(
            {"broker_trade_id": tid, "broker_order_id": str(t.get("order_id") if t.get("order_id") is not None else ""), "symbol": sym, "side": side, "volume": int(t.get("traded_volume") or 0), "price": float(t.get("traded_price") or 0), "amount": float(t.get("traded_amount") or 0), "traded_time": t.get("traded_time"), "commission": float(t.get("commission") or 0), "instrument_name": str(t.get("instrument_name") or "").strip(), "raw": {k: t.get(k) for k in t}}
        )

    with db.write_conn() as conn:
        # mirror raw broker state in dedicated tables
        conn.execute(
            "INSERT OR REPLACE INTO broker_account_snapshots(account_id,fetched_at,broker,cash,available_cash,frozen_cash,market_value,total_asset,currency,raw_json) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (account_id, now, "QMT", asset["cash"], asset["available_cash"], asset["frozen_cash"], asset["market_value"], asset["total_asset"], "CNY", json.dumps(asset, ensure_ascii=False, default=str)),
        )
        conn.execute("DELETE FROM broker_positions WHERE account_id=?", (account_id,))
        for p in positions:
            conn.execute(
                "INSERT INTO broker_positions(account_id,symbol,code,name,volume,can_use_volume,frozen_volume,avg_price,market_value,open_price,raw_json,fetched_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (account_id, p["symbol"], p["code"], p["name"], p["volume"], p["can_use_volume"], p["frozen_volume"], p["avg_price"], p["market_value"], p["open_price"], json.dumps(p["raw"], ensure_ascii=False, default=str), now),
            )
        conn.execute("DELETE FROM broker_orders WHERE account_id=?", (account_id,))
        for o in orders:
            conn.execute(
                "INSERT INTO broker_orders(account_id,broker_order_id,symbol,side,order_volume,traded_volume,price,traded_price,order_status,status_label,status_msg,order_remark,order_sysid,raw_json,fetched_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (account_id, o["broker_order_id"], o["symbol"], o["side"], o["order_volume"], o["traded_volume"], o["price"], o["traded_price"], o["order_status"], o["status_label"], o["status_msg"], o["order_remark"], o["order_sysid"], json.dumps(o["raw"], ensure_ascii=False, default=str), now),
            )
        conn.execute("DELETE FROM broker_trades WHERE account_id=?", (account_id,))
        for t in trades:
            conn.execute(
                "INSERT INTO broker_trades(account_id,broker_trade_id,broker_order_id,symbol,side,volume,price,amount,traded_time,raw_json,fetched_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (account_id, t["broker_trade_id"], t["broker_order_id"], t["symbol"], t["side"], t["volume"], t["price"], t["amount"], epoch_to_iso(t.get("traded_time")), json.dumps(t["raw"], ensure_ascii=False, default=str), now),
            )
        # mirror broker orders into the application's orders table (external orders + our submitted orders)
        local_rows = conn.execute("SELECT * FROM orders WHERE account_id=?", (account_id,)).fetchall()
        by_broker = {str(r["broker_order_id"]): dict(r) for r in local_rows if r["broker_order_id"]}
        by_id = {r["id"]: dict(r) for r in local_rows}
        local_id_for_broker: dict[str, str] = {bid: r["id"] for bid, r in by_broker.items()}
        for o in sorted(orders, key=lambda x: float(x.get("order_time") or 0)):
            bid = o["broker_order_id"]
            mapped = QMT_TO_LOCAL_STATUS.get(int(o["order_status"]), "unknown")
            local = by_broker.get(bid) or by_id.get(o["order_remark"])
            ts = epoch_to_iso(o.get("order_time")) or now
            filled_at = ts if mapped == "filled" else None
            if local:
                lid = local["id"]
                conn.execute(
                    "UPDATE orders SET symbol=?,status=?,filled_shares=?,filled_price=?,broker_order_id=?,error=?,updated_at=?,filled_at=COALESCE(?,filled_at) WHERE id=?",
                    (o["symbol"], mapped, o["traded_volume"], o["traded_price"] or o["price"], bid, (o["status_msg"] or None) if mapped in {"rejected", "failed", "unknown"} else None, now, filled_at, lid),
                )
                by_broker[bid] = {**local, "broker_order_id": bid}
            else:
                lid = "ext_" + bid
                name = o["instrument_name"] or next((p["name"] for p in positions if p["symbol"] == o["symbol"]), o["symbol"])
                conn.execute(
                    """INSERT OR IGNORE INTO orders(id,account_id,symbol,name,side,order_type,price,shares,filled_shares,filled_price,status,source,reason,plan_json,risk_json,created_at,updated_at,filled_at,broker_order_id,error)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (lid, account_id, o["symbol"], name, o["side"], "LIMIT", o["price"], o["order_volume"], o["traded_volume"], o["traded_price"] or None, mapped, "broker_external", "券商QMT端委托/外部委托同步", "{}", "{}", ts, now, filled_at, bid, o["status_msg"] or None),
                )
                conn.execute("UPDATE orders SET status=?,filled_shares=?,filled_price=?,broker_order_id=?,updated_at=?,filled_at=COALESCE(?,filled_at),error=? WHERE id=?", (mapped, o["traded_volume"], o["traded_price"] or o["price"], bid, now, filled_at, (o["status_msg"] or None) if mapped in {"rejected", "failed", "unknown"} else None, lid))
            local_id_for_broker[bid] = local["id"] if local else lid
        # Upsert QMT fills.  xtquant's query_stock_trades() only returns *today's* trades, so a
        # DELETE-and-rebuild would erase every prior day's real execution history on the next
        # sync.  Keep historical qfill_* rows and let the same broker_trade_id update in place.
        for t in trades:
            oid = local_id_for_broker.get(t["broker_order_id"])
            if not oid:
                # trade references an order not present; create minimal external order link
                oid = "ext_" + (t["broker_order_id"] or t["broker_trade_id"])
                if not conn.execute("SELECT 1 FROM orders WHERE id=?", (oid,)).fetchone():
                    conn.execute(
                        "INSERT INTO orders(id,account_id,symbol,name,side,order_type,price,shares,filled_shares,filled_price,status,source,reason,plan_json,risk_json,created_at,updated_at,filled_at,broker_order_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (oid, account_id, t["symbol"], t["instrument_name"] or t["symbol"], t["side"], "LIMIT", t["price"], t["volume"], t["volume"], t["price"], "filled", "broker_external", "券商QMT成交回报同步", "{}", "{}", now, now, now, t["broker_order_id"]),
                    )
            executed = epoch_to_iso(t.get("traded_time")) or now
            conn.execute(
                "INSERT OR REPLACE INTO fills(id,order_id,account_id,symbol,side,price,shares,amount,commission,transfer_fee,stamp_duty,total_fee,realized_pnl,trade_date,executed_at,broker_fill_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("qfill_" + t["broker_trade_id"], oid, account_id, t["symbol"], t["side"], t["price"], t["volume"], t["amount"], t["commission"], 0.0, 0.0, t["commission"], None, executed[:10], executed, t["broker_trade_id"]),
            )
        # real account baseline and cash mirror
        old = conn.execute("SELECT initial_cash FROM accounts WHERE id=?", (account_id,)).fetchone()
        initial = float(old["initial_cash"] or 0) if old else 0.0
        total_asset = float(asset.get("total_asset") or 0)
        if initial <= 0 and total_asset > 0:
            initial = total_asset
        conn.execute("UPDATE accounts SET initial_cash=?,cash=?,updated_at=? WHERE id=?", (initial, asset["cash"], now, account_id))
        conn.execute(
            "INSERT INTO broker_connections(account_id,last_attempt_at,last_success_at,last_error,terminal_path,latency_ms) VALUES (?,?,?,?,?,?) ON CONFLICT(account_id) DO UPDATE SET last_attempt_at=excluded.last_attempt_at,last_success_at=excluded.last_success_at,last_error='',latency_ms=excluded.latency_ms",
            (account_id, now, now, "", str((row.get("meta") or {}).get("qmt", {}).get("qmt_path") or ""), latency_ms),
        )
        db.audit(conn, "broker.sync", account_id, {"broker": "QMT", "asset_total": total_asset, "positions": len(positions), "orders": len(orders), "trades": len(trades), "latency_ms": latency_ms})


def _sync_qmt_account(account_id: str) -> dict[str, Any]:
    """Connect to official QMT terminal, read real asset/positions/orders/trades and persist to SQLite."""

    acc, cfg = _load_qmt_account(account_id)
    attempted = iso_now()
    _record_attempt_only(account_id, cfg.get("qmt_path") or "", attempted)
    started = time.time()
    client = QmtClient(cfg)
    try:
        client.connect()
        asset = client.query_asset()
        positions = client.query_positions()
        orders = client.query_orders()
        trades = client.query_trades()
        latency = round((time.time() - started) * 1000.0, 1)
        _persist_sync(account_id, acc, asset, positions, orders, trades, latency)
        return {"ok": True, "account": acct.get_account(account_id), "synced_at": iso_now(), "latency_ms": latency, "counts": {"positions": len([p for p in positions if int(p.get("volume") or 0) > 0]), "orders": len(orders), "trades": len(trades)}}
    except Exception as exc:  # noqa: BLE001
        msg = str(exc) if isinstance(exc, (QmtError, ValueError)) else f"{type(exc).__name__}: {str(exc)[:260]}"
        _record_connection(account_id, ok=False, error=msg, path=cfg.get("qmt_path") or "", latency_ms=round((time.time() - started) * 1000.0, 1))
        raise ValueError(f"QMT 券商连接/同步失败：{msg}") from exc
    finally:
        client.close()


def sync_qmt_account(account_id: str) -> dict[str, Any]:
    """Sync real QMT asset/positions/orders/trades; serialized per account."""

    with _qmt_account_lock(account_id):
        return _sync_qmt_account(account_id)


def _record_attempt_only(account_id: str, path: str, attempted: str) -> None:
    with db.write_conn() as conn:
        old = conn.execute("SELECT 1 FROM broker_connections WHERE account_id=?", (account_id,)).fetchone()
        if old:
            conn.execute("UPDATE broker_connections SET last_attempt_at=?, terminal_path=? WHERE account_id=?", (attempted, path, account_id))
        else:
            conn.execute("INSERT INTO broker_connections(account_id,last_attempt_at,terminal_path) VALUES (?,?,?)", (account_id, attempted, path))


def _submit_qmt_order(account_id: str, *, symbol: str, name: str, side: str, shares: int, price: float, order_type: str = "LIMIT", source: str = "manual", reason: str = "", plan: dict[str, Any] | None = None, risk: dict[str, Any] | None = None) -> dict[str, Any]:
    """Send a real order through QMT. Fail-closed: never records a fill until broker sync confirms it."""

    if order_type != "LIMIT":
        raise ValueError("QMT 实盘当前仅允许 LIMIT 限价委托；市价单请使用券商官方终端")
    symbol = symbol.lower(); side = side.lower(); price = round(float(price), 3)
    if side not in {"buy", "sell"} or not isinstance(shares, int) or shares <= 0:
        raise ValueError("委托方向或股数无效")
    if not math.isfinite(price) or price <= 0 or price > 1_000_000:
        raise ValueError("委托价无效")
    acc, cfg = _load_qmt_account(account_id)
    snap = acct.get_account(account_id)
    if not snap.get("broker_sync", {}).get("fetched_at"):
        raise ValueError("尚未同步券商资产/持仓：请先点击“同步券商”，确认真实资金与可卖数量后再下单。")
    board_lot, step, board = acct._lot_rule(symbol)
    if symbol.startswith("sh688"):
        if shares < 200 or (shares - 200) % 1 != 0:
            raise ValueError("科创板买入至少200股，之后可按1股递增")
    elif shares < board_lot or shares % board_lot != 0:
        raise ValueError(f"{board} 委托股数需为 {board_lot} 股的整数倍")
    risk_info: dict[str, Any] = {}
    if side == "buy":
        amount = shares * price
        fee = acct.calc_fees("buy", amount)
        avail = float(snap.get("available_cash") or 0)
        if amount + fee["total"] > avail + 0.01:
            raise ValueError(f"券商可用资金不足：需约 ¥{amount + fee['total']:,.2f}，券商同步可用 ¥{avail:,.2f}")
        equity = float(snap.get("equity") or 0)
        max_pct = float(snap.get("automation", {}).get("max_position_pct") or 25.0)
        existing = next((p.get("market_value") or 0 for p in snap.get("positions", []) if p["symbol"] == symbol), 0.0)
        max_value = equity * max_pct / 100.0
        if max_value > 0 and existing + amount > max_value + 0.01:
            raise ValueError(f"超过账户单票上限 {max_pct:.0f}%：该票现有约 ¥{existing:,.0f} + 本单 ¥{amount:,.0f} > 上限约 ¥{max_value:,.0f}。可先在自动规则中调整单票上限。")
        risk_info = {"amount": round(amount, 2), "estimated_fee": fee["total"], "available_cash": avail, "max_position_value": round(max_value, 2), "equity": equity}
    else:
        pos = next((p for p in snap.get("positions", []) if p["symbol"] == symbol), None)
        if not pos or shares > int(pos.get("available_shares") or 0):
            raise ValueError(f"券商可卖数量不足：当前可卖 {int((pos or {}).get('available_shares') or 0)} 股（以券商同步的真实可用数量为准，T+1 当日买入不可卖）")
        risk_info = {"available_to_sell": int(pos.get("available_shares") or 0)}
    now = iso_now()
    order_id = "qord_" + __import__("uuid").uuid4().hex[:12]
    with db.write_conn() as conn:
        conn.execute(
            "INSERT INTO orders(id,account_id,symbol,name,side,order_type,price,shares,filled_shares,status,source,reason,plan_json,risk_json,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (order_id, account_id, symbol, name or symbol, side, order_type, price, shares, 0, "submitting", source, reason, json.dumps(plan or {}, ensure_ascii=False, default=str), json.dumps(risk_info, ensure_ascii=False, default=str), now, now),
        )
        db.audit(conn, "order.submitting", account_id, {"order_id": order_id, "symbol": symbol, "side": side, "shares": shares, "price": price, "broker": "QMT", "source": source, "reason": reason})
    client = QmtClient(cfg)
    broker_id: int | None = None
    connected = False
    try:
        client.connect()
        connected = True
        broker_id = client.submit_order(symbol=symbol, side=side, shares=shares, price=price, remark=order_id, order_type=order_type)
        with db.write_conn() as conn:
            conn.execute("UPDATE orders SET broker_order_id=?,status='submitted',updated_at=? WHERE id=?", (str(broker_id), iso_now(), order_id))
            db.audit(conn, "order.submitted", account_id, {"order_id": order_id, "broker_order_id": broker_id, "symbol": symbol, "side": side, "shares": shares, "price": price, "broker": "QMT"})
    except Exception as exc:  # noqa: BLE001
        msg = str(exc) if isinstance(exc, (QmtError, ValueError)) else f"{type(exc).__name__}: {str(exc)[:240]}"
        qmt_stage = str(getattr(exc, "stage", "") or getattr(client, "stage", "") or "")
        # If connect()/subscribe() failed, no order was ever sent -> failed. If order_stock returned
        # an explicit rejection -> failed. A transport exception during order_stock is ambiguous
        # (the request may have reached the broker) -> unknown, never auto-retried.
        status = "failed" if (not connected or "拒绝" in msg or isinstance(exc, ValueError) or qmt_stage == "submit") else "unknown"
        with db.write_conn() as conn:
            conn.execute("UPDATE orders SET status=?,error=?,updated_at=? WHERE id=?", (status, msg[:500], iso_now(), order_id))
            db.audit(conn, "order.failed", account_id, {"order_id": order_id, "symbol": symbol, "side": side, "shares": shares, "price": price, "status": status, "error": msg[:300], "qmt_stage": qmt_stage, "connected": connected})
        raise ValueError(f"QMT 实盘委托未成功（{status}）：{msg}" + ("。若不确定是否已到券商，请勿重复下单，先点击“同步券商”核对委托。" if status == "unknown" else "")) from exc
    finally:
        client.close()
    sync_ok = True
    sync_error = ""
    try:
        _sync_qmt_account(account_id)
    except Exception as exc:  # noqa: BLE001
        sync_ok = False
        sync_error = str(exc)
        LOG.warning("post-submit sync failed: %s", exc)
    return {"ok": True, "order_id": order_id, "broker_order_id": broker_id, "status": "submitted", "sync_ok": sync_ok, "sync_error": sync_error, "account": acct.get_account(account_id)}


def submit_qmt_order(account_id: str, *, symbol: str, name: str, side: str, shares: int, price: float, order_type: str = "LIMIT", source: str = "manual", reason: str = "", plan: dict[str, Any] | None = None, risk: dict[str, Any] | None = None) -> dict[str, Any]:
    """Send a real limit order through QMT; serialized per account with sync/cancel/probe."""

    with _qmt_account_lock(account_id):
        return _submit_qmt_order(account_id, symbol=symbol, name=name, side=side, shares=shares, price=price, order_type=order_type, source=source, reason=reason, plan=plan, risk=risk)


def _cancel_qmt_order(order_id: str, reason: str = "") -> dict[str, Any]:
    with db.read_conn() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not order:
        raise ValueError("订单不存在")
    order = dict(order)
    acc, cfg = _load_qmt_account(order["account_id"])
    if order["status"] not in {"submitted", "partial", "pending_submit", "unknown"}:
        raise ValueError(f"当前委托状态为“{acct.ORDER_STATUS_LABEL.get(order['status'], order['status'])}”，不可撤单；请同步券商核对")
    if not order.get("broker_order_id"):
        raise ValueError("缺少券商委托编号，无法撤单；请先同步券商")
    client = QmtClient(cfg)
    try:
        client.connect()
        client.cancel_order(str(order["broker_order_id"]))
        with db.write_conn() as conn:
            db.audit(conn, "order.cancel_requested", order["account_id"], {"order_id": order_id, "broker_order_id": order["broker_order_id"], "reason": reason[:200], "broker": "QMT"})
    except Exception as exc:  # noqa: BLE001
        msg = str(exc) if isinstance(exc, (QmtError, ValueError)) else f"{type(exc).__name__}: {str(exc)[:220]}"
        raise ValueError(f"QMT 撤单请求未成功：{msg}") from exc
    finally:
        client.close()
    try:
        _sync_qmt_account(order["account_id"])
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "order_id": order_id, "account": acct.get_account(order["account_id"])}


def cancel_qmt_order(order_id: str, reason: str = "") -> dict[str, Any]:
    """Cancel a real QMT order; serialized per account with sync/submit/probe."""

    with db.read_conn() as conn:
        order = conn.execute("SELECT account_id FROM orders WHERE id=?", (order_id,)).fetchone()
    if not order:
        raise ValueError("订单不存在")
    with _qmt_account_lock(str(order["account_id"])):
        return _cancel_qmt_order(order_id, reason=reason)


def probe_qmt_account(account_id: str, *, timeout: float = 8.0, include_orders: bool = True) -> dict[str, Any]:
    """Read-only real-QMT probe for a configured qmt_real account (never sends orders)."""

    acc, cfg = _load_qmt_account(account_id)
    with _qmt_account_lock(account_id):
        result = probe_qmt_connection(cfg, timeout=timeout, include_orders=include_orders)
    result["account_id"] = account_id
    result["account_no_masked"] = acc.get("account_no_masked") or ""
    return result
