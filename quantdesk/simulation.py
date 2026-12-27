"""Forward paper-trading simulation driven by the same rules as the strategy lab.

This is a *shadow* simulation account: virtual money, next-open execution from
close signals, conservative costs.  It never touches a broker or 同花顺 account;
it runs forward in real time so the rules can be compared with the user's
official 同花顺模拟赛/模拟交易 record.

Timeline:
* Create account → take the latest **completed** daily bar (drop an in-progress
  bar before 15:05 on a trading day), generate next-session signals, record
  starting equity.
* ``run_account`` replays each session since the last signal date:
  execute pending orders at that session's open (next-open, no look-ahead),
  mark to market at close, then generate the next session's signals.
* If the app was closed for several sessions, all missed sessions are replayed
  in order on the next run, so execution stays deterministic.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from . import config, db
from .factors import extract_history
from .indicators import compute_features
from .market import get_kline, iso_now, now_cn
from .strategy_lab import (
    BACKTEST_DEFAULTS,
    STRATEGIES,
    STRATEGY_BY_ID,
    _metrics,
    _limit_pct,
    load_universe,
)

SIM_DISCLAIMER = (
    "本账户为QuantDesk内部虚拟资金模拟（影子账本），仅按日线收盘信号+次日开盘价仿真成交，"
    "不连接券商、不登录同花顺、不发送任何真实委托。它与同花顺官方模拟赛/模拟交易是两套独立系统；"
    "虚拟成交、滑点、手续费与真实模拟赛可能有差异，历史回测和模拟盈利均不代表未来实盘收益。"
)


def _features_for_simulation() -> tuple[dict[str, dict[str, Any]], str]:
    """Load the simulation universe with only completed daily bars."""

    uni = load_universe()
    now = now_cn()
    today = now.strftime("%Y-%m-%d")
    drop_today = now.weekday() < 5 and (now.hour, now.minute) < (15, 5)
    flows: dict[str, list[dict[str, Any]]] = {}
    try:
        with db.read_conn() as conn:
            for r in conn.execute("SELECT symbol,trade_date,main_net,super_large_net,large_net,main_net_pct FROM fund_flow_daily").fetchall():
                d = dict(r)
                flows.setdefault(d["symbol"], []).append(d)
    except Exception:
        flows = {}
    stocks: dict[str, dict[str, Any]] = {}
    for it in uni.get("items", []):
        sym = it["symbol"]
        try:
            raw = extract_history(get_kline(sym, days=520))
        except Exception:
            continue
        if len(raw) < BACKTEST_DEFAULTS["min_bars"]:
            continue
        raw["date"] = raw["date"].astype(str)
        if drop_today:
            raw = raw[raw["date"] < today]
        if len(raw) < BACKTEST_DEFAULTS["min_bars"]:
            continue
        flow = pd.DataFrame(flows[sym]) if sym in flows else None
        feats = compute_features(raw, flow=flow)
        feats["limit_pct"] = _limit_pct(it["code"], it["name"])
        stocks[sym] = {"meta": it, "df": feats}
    if not stocks:
        raise RuntimeError("模拟盘无法加载行情数据")
    latest = max(str(s["df"]["date"].iloc[-1]) for s in stocks.values())
    return stocks, latest


def _sessions(stocks: dict[str, dict[str, Any]]) -> list[str]:
    ds: set[str] = set()
    for s in stocks.values():
        ds.update(s["df"]["date"].astype(str).tolist())
    return sorted(ds)


def _bar(stocks: dict[str, dict[str, Any]], sym: str, date: str) -> pd.Series | None:
    s = stocks.get(sym)
    if not s:
        return None
    df = s["df"]
    m = df["date"].astype(str) == date
    if not m.any():
        return None
    return df.loc[m].iloc[0]


def _benchmark_curve(stocks: dict[str, dict[str, Any]], sessions: list[str], after_date: str, through_date: str) -> dict[str, float]:
    """Equal-weight daily rebalanced curve starting at 100000 on ``after_date``."""

    by_date: dict[str, list[float]] = {d: [] for d in sessions if after_date < d <= through_date}
    for s in stocks.values():
        df = s["df"]
        for d, r in zip(df["date"].astype(str), df["ret1"]):
            if d in by_date and np.isfinite(r):
                by_date[d].append(float(r) / 100.0)
    level = 100000.0
    out: dict[str, float] = {}
    for d in sorted(by_date):
        rs = by_date[d]
        if rs:
            level *= 1.0 + float(np.mean(rs))
        out[d] = level
    return out


def _load_account(conn, account_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM sim_accounts WHERE id=?", (account_id,)).fetchone()
    if not row:
        raise KeyError(f"模拟账户不存在: {account_id}")
    d = dict(row)
    d["params"] = json.loads(d.get("params_json") or "{}")
    return d


def _positions(conn, account_id: str) -> dict[str, dict[str, Any]]:
    return {r["symbol"]: dict(r) for r in conn.execute("SELECT * FROM sim_positions WHERE account_id=? ORDER BY id", (account_id,)).fetchall()}


def _equity_rows(conn, account_id: str) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT date,equity,cash,market_value,benchmark,invested_pct FROM sim_equity WHERE account_id=? ORDER BY date", (account_id,)).fetchall()]


def _generate_signals(conn, account: dict[str, Any], stocks: dict[str, dict[str, Any]], date: str, cash: float, positions: dict[str, dict[str, Any]], params: dict[str, Any]) -> int:
    """Evaluate rules at ``date`` close and insert pending orders for the next session."""

    strategy = STRATEGY_BY_ID[account["strategy_id"]]
    acc_id = account["id"]
    today = iso_now()
    created = 0
    # Update peak close & evaluate exits for open positions.
    for sym, pos in list(positions.items()):
        row = _bar(stocks, sym, date)
        if row is None:
            continue
        px = float(row["close"])
        peak = max(float(pos.get("peak_close") or px), px)
        conn.execute("UPDATE sim_positions SET peak_close=?, updated_at=? WHERE account_id=? AND symbol=?", (peak, today, acc_id, sym))
        pos["peak_close"] = peak
        exit_sig = bool(strategy["sell"](stocks[sym]["df"])[stocks[sym]["df"].index[stocks[sym]["df"]["date"].astype(str) == date][0]])
        stop = bool(pos.get("stop_price")) and px <= float(pos["stop_price"])
        trail = bool(strategy.get("trail_stop_pct")) and px <= peak * (1.0 - float(strategy["trail_stop_pct"]))
        if strategy.get("stop_loss_pct") and not stop and px <= float(pos["entry_price"]) * (1.0 - float(strategy["stop_loss_pct"])):
            stop = True
        if exit_sig or stop or trail:
            if stop:
                reason = "风控止损：收盘较成本跌≥%.0f%%" % (float(strategy.get("stop_loss_pct") or 0.0) * 100.0)
            elif trail:
                reason = "移动止盈：自持仓最高收盘回撤≥%.0f%%" % (float(strategy.get("trail_stop_pct") or 0.0) * 100.0)
            else:
                reason = "卖出信号：" + strategy["sell_cn"]
            exists = conn.execute("SELECT id FROM sim_pending_orders WHERE account_id=? AND symbol=? AND side='sell' AND status='pending'", (acc_id, sym)).fetchone()
            if not exists:
                conn.execute(
                    "INSERT INTO sim_pending_orders(account_id,symbol,code,name,side,signal_date,execute_after,signal_price,reason,status,note,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (acc_id, sym, pos["code"], pos["name"], "sell", date, date, px, reason, "pending", "次日开盘价卖出（模拟）", today, today),
                )
                conn.execute("INSERT OR IGNORE INTO sim_signals(account_id,signal_date,symbol,code,name,action,price,reason,created_at) VALUES (?,?,?,?,?,?,?,?,?)", (acc_id, date, sym, pos["code"], pos["name"], "sell", px, reason, today))
                created += 1
    # Entries only for symbols without a position.
    slot_limit = int(params.get("max_positions", 5))
    for sym, s in stocks.items():
        if sym in positions:
            continue
        df = s["df"]
        idx = df.index[df["date"].astype(str) == date]
        if len(idx) == 0:
            continue
        i = int(idx[0])
        if not bool(strategy["buy"](df).fillna(False).iloc[i]):
            continue
        exists = conn.execute("SELECT id FROM sim_pending_orders WHERE account_id=? AND symbol=? AND side='buy' AND status='pending'", (acc_id, sym)).fetchone()
        if exists:
            continue
        # Limit pending buy orders to a sensible number; fill first available slots next open.
        pend_count = conn.execute("SELECT COUNT(*) AS n FROM sim_pending_orders WHERE account_id=? AND status='pending' AND side='buy'", (acc_id,)).fetchone()["n"]
        if pend_count >= max(slot_limit * 4, 20):
            break
        meta = s["meta"]
        px = float(df.at[i, "close"])
        reason = "买入信号：" + strategy["buy_cn"]
        conn.execute(
            "INSERT INTO sim_pending_orders(account_id,symbol,code,name,side,signal_date,execute_after,signal_price,reason,status,note,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (acc_id, sym, meta["code"], meta["name"], "buy", date, date, px, reason, "pending", "次日开盘价买入（模拟）", today, today),
        )
        conn.execute("INSERT OR IGNORE INTO sim_signals(account_id,signal_date,symbol,code,name,action,price,reason,created_at) VALUES (?,?,?,?,?,?,?,?,?)", (acc_id, date, sym, meta["code"], meta["name"], "buy", px, reason, today))
        created += 1
    return created


def run_account(account_id: str, *, force: bool = False) -> dict[str, Any]:
    """Replay all new sessions for one simulation account and return its full state."""

    now = iso_now()
    stocks, latest = _features_for_simulation()
    sessions = _sessions(stocks)
    with db.write_conn() as conn:
        account = _load_account(conn, account_id)
        if account["status"] != "active":
            return get_account(account_id)
        strategy = STRATEGY_BY_ID[account["strategy_id"]]
        params = {**BACKTEST_DEFAULTS, **account.get("params", {})}
        last = account.get("last_signal_date")
        cash = float(account["cash"])
        created_date = account["started_at"][:10]
        # Creation: initial equity row is written by create_account; generate signals for the latest completed close.
        if not last:
            positions = _positions(conn, account_id)
            now_dt = now_cn()
            # If the account is created during a trading session (before 15:05),
            # the previous close signal's next-open would already be in the past.
            # Skip it and start signalling from today's close instead.
            intraday_creation = now_dt.weekday() < 5 and (now_dt.hour, now_dt.minute) < (15, 5)
            if not intraday_creation:
                _generate_signals(conn, account, stocks, latest, cash, positions, params)
            conn.execute("UPDATE sim_accounts SET last_signal_date=?, last_run_at=?, updated_at=? WHERE id=?", (latest, now, now, account_id))
            last = latest
        # Replay sessions strictly after the last signal date up to the latest completed bar.
        replay = [d for d in sessions if last < d <= latest]
        if replay:
            # Ensure benchmark base row exists on the creation date.
            row0 = conn.execute("SELECT date FROM sim_equity WHERE account_id=? ORDER BY date LIMIT 1", (account_id,)).fetchone()
            base_date = row0["date"] if row0 else created_date
            bench = _benchmark_curve(stocks, sessions, base_date, latest)
            for d in replay:
                # -------- A) execute pending orders at d's open --------
                positions = _positions(conn, account_id)
                pending = [dict(r) for r in conn.execute("SELECT * FROM sim_pending_orders WHERE account_id=? AND status='pending' AND execute_after < ? ORDER BY CASE side WHEN 'sell' THEN 0 ELSE 1 END, id", (account_id, d)).fetchall()]
                # sell first
                for o in pending:
                    if o["side"] != "sell":
                        continue
                    pos = positions.get(o["symbol"])
                    if not pos:
                        conn.execute("UPDATE sim_pending_orders SET status='skipped',note=?,updated_at=? WHERE id=?", ("已无持仓，撤单", now, o["id"]))
                        continue
                    bar = _bar(stocks, o["symbol"], d)
                    if bar is None:
                        continue
                    open_px = float(bar["open"])
                    prev_close = float(_bar(stocks, o["symbol"], _prev_session(sessions, d))["close"]) if _bar(stocks, o["symbol"], _prev_session(sessions, d)) is not None else open_px
                    lim = float(bar.get("limit_pct") or 0.10)
                    if open_px <= prev_close * (1.0 - lim + 0.002):
                        conn.execute("UPDATE sim_pending_orders SET status='skipped',note=?,updated_at=? WHERE id=?", ("开盘跌停，模拟无法卖出", now, o["id"]))
                        continue
                    fill = max(0.01, open_px * (1.0 - params["slippage"]))
                    shares = int(pos["shares"])
                    amount = shares * fill
                    commission = max(params["min_fee"], amount * params["fee_rate"])
                    stamp = amount * params["stamp_tax"]
                    proceeds = amount - commission - stamp
                    cash += proceeds
                    pnl = proceeds - float(pos["cost_basis"])
                    hold_days = _holding_days(sessions, str(pos["entry_date"]), d)
                    conn.execute(
                        "INSERT INTO sim_trades(account_id,symbol,code,name,side,trade_date,entry_date,price,shares,amount,fee,pnl,pnl_pct,hold_days,reason,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (account_id, pos["symbol"], pos["code"], pos["name"], "sell", d, pos["entry_date"], round(fill, 3), shares, round(amount, 2), round(commission + stamp, 2), round(pnl, 2), round(pnl / float(pos["cost_basis"]) * 100.0, 2), hold_days, o["reason"], now),
                    )
                    conn.execute("DELETE FROM sim_positions WHERE account_id=? AND symbol=?", (account_id, pos["symbol"]))
                    conn.execute("UPDATE sim_pending_orders SET status='filled',fill_date=?,fill_price=?,fill_shares=?,updated_at=? WHERE id=?", (d, round(fill, 3), shares, now, o["id"]))
                    positions.pop(pos["symbol"], None)
                # buys
                positions = _positions(conn, account_id)
                defense_mode = str(account.get("params", {}).get("defense_mode") or "normal")
                for o in pending:
                    if o["side"] != "buy":
                        continue
                    if defense_mode == "paused":
                        conn.execute("UPDATE sim_pending_orders SET status='skipped',note=?,updated_at=? WHERE id=?", ("防守模式：暂停新开仓（复盘风控），本条买入不执行", now, o["id"]))
                        continue
                    if o["symbol"] in positions:
                        conn.execute("UPDATE sim_pending_orders SET status='skipped',note=?,updated_at=? WHERE id=?", ("已持仓，不重复买入", now, o["id"]))
                        continue
                    bar = _bar(stocks, o["symbol"], d)
                    if bar is None:
                        continue
                    if len(positions) >= int(params.get("max_positions", 5)):
                        conn.execute("UPDATE sim_pending_orders SET status='skipped',note=?,updated_at=? WHERE id=?", ("模拟盘仓位已满（最多%d只），放弃本次买入" % int(params.get("max_positions", 5)), now, o["id"]))
                        continue
                    open_px = float(bar["open"])
                    prev_s = _prev_session(sessions, d)
                    prev_bar = _bar(stocks, o["symbol"], prev_s) if prev_s else None
                    prev_close = float(prev_bar["close"]) if prev_bar is not None else open_px
                    lim = float(bar.get("limit_pct") or 0.10)
                    if open_px >= prev_close * (1.0 + lim - 0.002):
                        conn.execute("UPDATE sim_pending_orders SET status='skipped',note=?,updated_at=? WHERE id=?", ("开盘涨停，模拟无法买入", now, o["id"]))
                        continue
                    fill = open_px * (1.0 + params["slippage"])
                    prev_vals = []
                    for ps, pp in positions.items():
                        pb = _bar(stocks, ps, prev_s) if prev_s else None
                        prev_vals.append(pp["shares"] * float(pb["close"]) if pb is not None else pp["shares"] * float(pp["entry_price"]))
                    equity_ref = cash + sum(prev_vals)
                    size_factor = 0.5 if defense_mode == "half" else 1.0
                    budget = min(cash, equity_ref * float(params["position_pct"]) * size_factor)
                    gross_budget = budget / (1.0 + params["fee_rate"])
                    shares = int(gross_budget // (fill * 100.0)) * 100
                    if shares < 100:
                        conn.execute("UPDATE sim_pending_orders SET status='skipped',note=?,updated_at=? WHERE id=?", ("可用资金不足一手（100股），未成交", now, o["id"]))
                        continue
                    amount = shares * fill
                    commission = max(params["min_fee"], amount * params["fee_rate"])
                    total_cost = amount + commission
                    if total_cost > cash:
                        shares -= 100
                        if shares < 100:
                            conn.execute("UPDATE sim_pending_orders SET status='skipped',note=?,updated_at=? WHERE id=?", ("可用资金不足一手（100股），未成交", now, o["id"]))
                            continue
                        amount = shares * fill
                        commission = max(params["min_fee"], amount * params["fee_rate"])
                        total_cost = amount + commission
                    cash -= total_cost
                    stop_price = fill * (1.0 - float(strategy["stop_loss_pct"])) if strategy.get("stop_loss_pct") else None
                    conn.execute(
                        "INSERT INTO sim_positions(account_id,symbol,code,name,shares,entry_price,entry_date,cost_basis,peak_close,stop_price,last_price,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (account_id, o["symbol"], o["code"], o["name"], shares, round(fill, 3), d, round(total_cost, 2), open_px, stop_price, open_px, now),
                    )
                    conn.execute(
                        "INSERT INTO sim_trades(account_id,symbol,code,name,side,trade_date,entry_date,price,shares,amount,fee,pnl,pnl_pct,hold_days,reason,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (account_id, o["symbol"], o["code"], o["name"], "buy", d, d, round(fill, 3), shares, round(amount, 2), round(commission, 2), None, None, None, o["reason"], now),
                    )
                    conn.execute("UPDATE sim_pending_orders SET status='filled',fill_date=?,fill_price=?,fill_shares=?,updated_at=? WHERE id=?", (d, round(fill, 3), shares, now, o["id"]))
                    positions[o["symbol"]] = {"symbol": o["symbol"], "shares": shares, "entry_price": fill, "entry_date": d, "cost_basis": total_cost}
                # -------- B) mark to market at d close --------
                positions = _positions(conn, account_id)
                mv = 0.0
                for sym, pos in positions.items():
                    bar = _bar(stocks, sym, d)
                    px = float(bar["close"]) if bar is not None else float(pos.get("entry_price") or 0)
                    mv += pos["shares"] * px
                    conn.execute("UPDATE sim_positions SET last_price=?, updated_at=? WHERE account_id=? AND symbol=?", (round(px, 3), now, account_id, sym))
                equity = cash + mv
                invested = mv / equity * 100.0 if equity > 0 else 0.0
                conn.execute("INSERT OR REPLACE INTO sim_equity(account_id,date,equity,cash,market_value,benchmark,invested_pct) VALUES (?,?,?,?,?,?,?)", (account_id, d, round(equity, 2), round(cash, 2), round(mv, 2), round(bench.get(d, 100000.0), 2), round(invested, 1)))
                # -------- C) close signals for next session --------
                _generate_signals(conn, account, stocks, d, cash, positions, params)
                conn.execute("UPDATE sim_accounts SET cash=?, last_signal_date=?, last_equity_date=?, updated_at=? WHERE id=?", (round(cash, 2), d, d, now, account_id))
                account = _load_account(conn, account_id)
            conn.execute("UPDATE sim_accounts SET last_run_at=?, updated_at=? WHERE id=?", (now, now, account_id))
        else:
            conn.execute("UPDATE sim_accounts SET last_run_at=?, updated_at=? WHERE id=?", (now, now, account_id))
    return get_account(account_id)


def _prev_session(sessions: list[str], d: str) -> str | None:
    try:
        i = sessions.index(d)
    except ValueError:
        return None
    return sessions[i - 1] if i > 0 else None


def _holding_days(sessions: list[str], entry: str, exit_: str) -> int:
    try:
        a, b = sessions.index(entry), sessions.index(exit_)
        return max(0, b - a)
    except ValueError:
        return 0


def create_account(strategy_id: str, name: str | None = None, initial_cash: float = 100000.0, *, params: dict[str, Any] | None = None) -> dict[str, Any]:
    if strategy_id not in STRATEGY_BY_ID:
        raise ValueError(f"未知策略: {strategy_id}")
    if initial_cash < 10000 or initial_cash > 10_000_000:
        raise ValueError("初始资金需在1万–1000万之间")
    strategy = STRATEGY_BY_ID[strategy_id]
    now = iso_now()
    date = now[:10]
    acc_id = "sim_" + uuid.uuid4().hex[:10]
    p = {"max_positions": 5, "position_pct": 0.20, "defense_mode": "normal", **(params or {})}
    nm = (name or f"{strategy['name'].split(' · ')[0]} · 10万模拟盘").strip()[:80]
    with db.write_conn() as conn:
        conn.execute(
            "INSERT INTO sim_accounts(id,name,strategy_id,strategy_name,initial_cash,cash,status,params_json,note,created_at,started_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (acc_id, nm, strategy_id, strategy["name"], float(initial_cash), float(initial_cash), "active", json.dumps(p, ensure_ascii=False), "开盘前生成信号，次日开盘价仿真成交；T+1；100股整数倍；含佣金/印花税/滑点。", now, now, now),
        )
        conn.execute("INSERT INTO sim_equity(account_id,date,equity,cash,market_value,benchmark,invested_pct) VALUES (?,?,?,?,?,?,?)", (acc_id, date, float(initial_cash), float(initial_cash), 0.0, 100000.0, 0.0))
    return run_account(acc_id, force=True)


def get_account(account_id: str) -> dict[str, Any]:
    with db.read_conn() as conn:
        account = _load_account(conn, account_id)
        positions = [dict(r) for r in conn.execute("SELECT * FROM sim_positions WHERE account_id=? ORDER BY id", (account_id,)).fetchall()]
        trades = [dict(r) for r in conn.execute("SELECT * FROM sim_trades WHERE account_id=? ORDER BY trade_date,id", (account_id,)).fetchall()]
        pending = [dict(r) for r in conn.execute("SELECT * FROM sim_pending_orders WHERE account_id=? AND status='pending' ORDER BY CASE side WHEN 'sell' THEN 0 ELSE 1 END,id", (account_id,)).fetchall()]
        equity = _equity_rows(conn, account_id)
        signals = [dict(r) for r in conn.execute("SELECT * FROM sim_signals WHERE account_id=? ORDER BY signal_date DESC,id DESC LIMIT 60", (account_id,)).fetchall()]
        recent_orders = [dict(r) for r in conn.execute("SELECT * FROM sim_pending_orders WHERE account_id=? AND status!='pending' ORDER BY updated_at DESC,id DESC LIMIT 40", (account_id,)).fetchall()]
    strategy = STRATEGY_BY_ID[account["strategy_id"]]
    # Mark positions with latest known close from cached bars (read only; no network).
    latest_price: dict[str, float] = {}
    for pos in positions:
        sym = pos["symbol"]
        try:
            cache = config.STOCK_CACHE_DIR / f"{sym}.json"
            if cache.exists():
                rows = json.loads(cache.read_text(encoding="utf-8")).get("rows") or []
                if rows:
                    latest_price[sym] = float(rows[-1][2])
        except Exception:
            pass
    mv = 0.0
    unrealized = 0.0
    for pos in positions:
        px = float(pos.get("last_price") or 0) or latest_price.get(pos["symbol"], float(pos["entry_price"]))
        pos["last_price"] = round(px, 3)
        pos["market_value"] = round(pos["shares"] * px, 2)
        pos["unrealized_pnl"] = round(pos["shares"] * px - float(pos["cost_basis"]), 2)
        pos["unrealized_pct"] = round(pos["unrealized_pnl"] / float(pos["cost_basis"]) * 100.0, 2) if pos["cost_basis"] else 0.0
        mv += pos["shares"] * px
        unrealized += pos["unrealized_pnl"]
    cash = float(account["cash"])
    total_equity = cash + mv
    realized = sum(float(t.get("pnl") or 0) for t in trades if t["side"] == "sell")
    curve = [{"date": r["date"], "equity": r["equity"], "cash": r["cash"], "market_value": r["market_value"], "benchmark": r.get("benchmark") or 100000.0, "invested_pct": r.get("invested_pct") or 0.0} for r in equity]
    metrics = _metrics(curve, trades, float(account["initial_cash"]))
    return {
        "account": {
            **{k: account[k] for k in ["id", "name", "strategy_id", "strategy_name", "initial_cash", "status", "started_at", "created_at", "updated_at", "last_run_at", "last_signal_date", "last_equity_date", "note"]},
            "cash": round(cash, 2), "market_value": round(mv, 2), "total_equity": round(total_equity, 2),
            "total_pnl": round(total_equity - float(account["initial_cash"]), 2),
            "total_return_pct": round((total_equity / float(account["initial_cash"]) - 1.0) * 100.0, 2),
            "realized_pnl": round(realized, 2), "unrealized_pnl": round(unrealized, 2),
            "params": account.get("params", {}), "benchmark_return_pct": metrics.get("benchmark_return_pct", 0.0),
            "excess_return_pct": metrics.get("excess_return_pct", 0.0),
        },
        "strategy": {k: strategy.get(k) for k in ["id", "name", "group", "source", "buy_cn", "sell_cn", "display_rule", "definition", "thesis", "stop_loss_pct", "trail_stop_pct", "flow_required"]},
        "positions": positions, "trades": trades, "pending_orders": pending, "recent_orders": recent_orders,
        "signals": signals, "equity": curve, "metrics": metrics, "disclaimer": SIM_DISCLAIMER,
    }


def list_accounts() -> list[dict[str, Any]]:
    with db.read_conn() as conn:
        ids = [r["id"] for r in conn.execute("SELECT id FROM sim_accounts ORDER BY created_at DESC").fetchall()]
    out = []
    for i in ids:
        try:
            st = get_account(i)
            out.append({"account": st["account"], "positions": st["positions"], "pending_orders": st["pending_orders"], "strategy": st["strategy"], "metrics": st["metrics"]})
        except Exception:
            continue
    return out


def set_defense_mode(account_id: str, mode: str, reason: str = "") -> dict[str, Any]:
    """Apply a risk throttle to future buys only: normal / half (new positions half size) / paused (no new buys).

    Existing positions keep their original stop/target rules; sells always execute.
    This is an explicit risk-control action from the review loop, not an automatic
    re-optimisation of indicator parameters.
    """

    if mode not in ("normal", "half", "paused"):
        raise ValueError("防守模式只能是 normal / half / paused")
    now = iso_now()
    with db.write_conn() as conn:
        account = _load_account(conn, account_id)
        p = dict(account.get("params") or {})
        old = str(p.get("defense_mode") or "normal")
        p["defense_mode"] = mode
        p["defense_reason"] = (reason or "")[:300]
        p["defense_set_at"] = now
        conn.execute("UPDATE sim_accounts SET params_json=?, updated_at=? WHERE id=?", (json.dumps(p, ensure_ascii=False), now, account_id))
    state = get_account(account_id)
    state["defense_change"] = {"from": old, "to": mode, "reason": (reason or "")[:300], "at": now}
    return state
