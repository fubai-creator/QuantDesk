"""V3.11 high-board sentiment paper candidate (research only, never auto-live).

The research team's strongest current short-term candidate is C2:
  W1_k54: non-ST, >=3 consecutive limit-up boards, 60-day limit-up heat percentile >= 54/60.
  W2: new leader (>=2 boards, today's sample highest, lower than yesterday's highest, prior day limit-up).
Entry T+1 open; exit earliest T+2 close; 5 slots x 20%; W1 priority then turnover amount.

This module keeps a frozen 800-stock research universe and a rolling n_lu history
(seed generated from build/research_v311/profit/data).  Daily updates use the live
market cache after close.  It is a paper/observation feed: it never places orders.
"""
from __future__ import annotations

import copy
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from . import config
from . import high_board_seed as seed
from .trading_calendar import next_trading_day

LOG = logging.getLogger("quantdesk.high_board")
MODEL_VERSION = "v311-c2-paper-1"
HEAT_MIN_K = 54  # 54/60 = 0.90; do not compare float32 0.9 directly.
MAX_PLANS = 5
HISTORY_KEEP = 130
PAPER_MAX_TRADES = 500
_UNIVERSE_BY_SYMBOL = {x["symbol"]: x for x in seed.UNIVERSE}

DISCLAIMER = (
    "高标极热/卡位新龙头 C2 是高风险研究候选，当前只做 paper/观察，不自动下单、不保证收益。"
    "回测正收益不代表未来；连板股可能单日大幅回撤，历史阈值存在探索性/多重检验问题。"
)


def _state_path() -> Path:
    return Path(config.DATA_DIR) / "high_board_state.json"


def _rows_from_universe(universe: list[dict[str, Any]]) -> list[dict[str, Any]]:
    wanted = {x["symbol"] for x in seed.UNIVERSE}
    return [x for x in (universe or []) if isinstance(x, dict) and x.get("symbol") in wanted]


def _is_st(name: str) -> bool:
    return "ST" in str(name or "").upper()


def _limit_pct(row: dict[str, Any]) -> float:
    name = str(row.get("name") or "")
    board = str(row.get("board") or "")
    if _is_st(name):
        return 5.0
    if "创业" in board or "科创" in board:
        return 20.0
    if "北" in board:
        return 30.0
    return 10.0


def _count_limit_up(universe: list[dict[str, Any]]) -> int:
    n = 0
    for row in _rows_from_universe(universe):
        try:
            chg = float(row.get("change_pct"))
        except (TypeError, ValueError):
            continue
        if chg >= _limit_pct(row) - 0.35:
            n += 1
    return n


def _high_rows_from_short_term(short_term: dict[str, Any]) -> list[dict[str, Any]]:
    wanted = {x["symbol"] for x in seed.UNIVERSE}
    out: list[dict[str, Any]] = []
    for r in (short_term or {}).get("limit_up") or []:
        if not isinstance(r, dict):
            continue
        sym = str(r.get("symbol") or "")
        if sym not in wanted or _is_st(r.get("name") or ""):
            continue
        try:
            boards = int(r.get("boards") or 1)
        except (TypeError, ValueError):
            boards = 1
        if boards < 2:
            continue
        out.append(
            {
                "symbol": sym,
                "name": str(r.get("name") or ""),
                "boards": boards,
                "amount_yi": round(float(r.get("amount_yi") or 0.0), 3),
            }
        )
    out.sort(key=lambda x: (-x["boards"], -x["amount_yi"], x["symbol"]))
    return out


def _lu_ma3_values(history: list[dict[str, Any]]) -> list[float | None]:
    n = [float(x.get("n_lu") or 0.0) for x in history]
    out: list[float | None] = []
    for i in range(len(n)):
        if i == 0:
            out.append(None)
        elif i == 1:
            out.append((n[0] + n[1]) / 2.0)
        else:
            out.append(sum(n[i - 2 : i + 1]) / 3.0)
    return out


def heat_k(history: list[dict[str, Any]]) -> tuple[int | None, float | None]:
    """Return (k_step in 0..60, current lu_ma3). Mirrors rolling_pct(win=60,minp=30)."""

    vals = _lu_ma3_values(history)
    if not vals or vals[-1] is None:
        return None, None
    cur = float(vals[-1])
    window = [float(v) for v in vals[-60:] if v is not None]
    if len(window) < 30:
        return None, cur
    pct = sum(1 for v in window if v <= cur) / float(len(window))
    return int(round(pct * 60.0)), cur


def _state_from_seed() -> dict[str, Any]:
    history = [
        {"date": x["date"], "n_lu": int(x["n_lu"]), "max_streak": int(x["max_streak"])}
        for x in seed.SENTIMENT
    ]
    snap = copy.deepcopy(seed.LAST_SNAPSHOT)
    state = {
        "version": MODEL_VERSION,
        "universe_size": len(seed.UNIVERSE),
        "history": history,
        "snapshot": snap,
        "updated_at": None,
    }
    _recompute(state)
    return state


def _recompute(state: dict[str, Any]) -> None:
    history = state.get("history") or []
    snap = state.get("snapshot") or {}
    k, cur = heat_k(history)
    rows = snap.get("rows") or []
    max_streak = int(snap.get("max_streak") or 0)
    prev_max = int(history[-2].get("max_streak") or 0) if len(history) >= 2 else 0
    w1: list[dict[str, Any]] = []
    w2: list[dict[str, Any]] = []
    if k is not None and k >= HEAT_MIN_K:
        w1 = [dict(r, source="W1", source_label="高标极热 W1_k54") for r in rows if int(r.get("boards") or 0) >= 3 and not _is_st(r.get("name") or "")]
    if max_streak >= 2 and max_streak < prev_max:
        w2 = [
            dict(r, source="W2", source_label="卡位新龙头 W2")
            for r in rows
            if int(r.get("boards") or 0) == max_streak and int(r.get("boards") or 0) >= 2 and not _is_st(r.get("name") or "")
        ]
    # W1 wins overlaps; W1 always ranks before W2; within a source rank by amount desc.
    w1.sort(key=lambda x: (-float(x.get("amount_yi") or 0.0), x["symbol"]))
    w2 = [r for r in w2 if r["symbol"] not in {x["symbol"] for x in w1}]
    w2.sort(key=lambda x: (-float(x.get("amount_yi") or 0.0), x["symbol"]))
    plans: list[dict[str, Any]] = []
    state["signals"] = [
        {"symbol": r["symbol"], "name": r.get("name") or "", "boards": int(r.get("boards") or 0), "amount_yi": r.get("amount_yi"), "source": r.get("source")}
        for r in (w1 + w2)
    ]
    sig_date = str(snap.get("date") or (history[-1].get("date") if history else ""))
    next_session = next_trading_day(sig_date) if sig_date else None
    for r in (w1 + w2)[:MAX_PLANS]:
        plans.append(
            {
                "symbol": r["symbol"],
                "name": r.get("name") or "",
                "boards": int(r.get("boards") or 0),
                "amount_yi": r.get("amount_yi"),
                "source": r.get("source"),
                "source_label": r.get("source_label"),
                "signal_date": sig_date,
                "entry_session": next_session,
                "entry_rule": "T+1 开盘买入（开盘涨停/一字/停牌不买；本 C2 候选不额外设高开阈值；仅 paper/人工执行）",
                "exit_rule": "最早 T+2 收盘卖出；T+2 收盘跌停/停牌顺延至次日开盘；T+1 当日不可卖",
                "risk": "连板高位波动极大；单票≤20%、最多5仓、不加杠杆；仅 paper/人工执行",
            }
        )
    state["signal_date"] = sig_date
    state["next_session"] = next_session
    state["heat"] = {
        "k_step": k,
        "k_min": HEAT_MIN_K,
        "lu_ma3": round(cur, 4) if cur is not None else None,
        "n_lu": int(history[-1].get("n_lu") or 0) if history else 0,
        "window": 60,
        "is_hot": bool(k is not None and k >= HEAT_MIN_K),
    }
    state["w1_count"] = len(w1)
    state["w2_count"] = len(w2)
    state["plans"] = plans
    paper_trades = state.setdefault("paper_trades", [])
    seen_ids = {t.get("id") for t in paper_trades if isinstance(t, dict)}
    for p in plans:
        pid = f"{p.get('signal_date')}:{p.get('symbol')}:{p.get('source')}"
        if pid in seen_ids:
            continue
        seen_ids.add(pid)
        entry_session = p.get("entry_session")
        paper_trades.append(
            {
                "id": pid,
                "symbol": p.get("symbol"),
                "name": p.get("name") or "",
                "source": p.get("source"),
                "boards": p.get("boards"),
                "signal_date": p.get("signal_date"),
                "entry_session": entry_session,
                "exit_session": next_trading_day(entry_session) if entry_session else None,
                "status": "pending_entry",
                "entry_open": None,
                "entry_prev_close": None,
                "exit_price": None,
                "exit_date": None,
                "gross_pct": None,
                "net_10w_pct": None,
                "net_1w_pct": None,
                "blocked_reason": None,
                "data_error": None,
                "created_at": state.get("updated_at"),
            }
        )
    state["paper_trades"] = paper_trades[-PAPER_MAX_TRADES:]
    state["max_streak"] = max_streak
    state["prev_max_streak"] = prev_max
    state["history_tail"] = [
        {"date": x["date"], "n_lu": int(x["n_lu"]), "max_streak": int(x["max_streak"])} for x in history[-25:]
    ]


def load_state() -> dict[str, Any]:
    path = _state_path()
    if path.exists():
        try:
            state = json.loads(path.read_text("utf-8"))
            if state.get("version") == MODEL_VERSION and isinstance(state.get("history"), list):
                return state
        except Exception as exc:  # noqa: BLE001
            LOG.warning("high_board state read failed, using seed: %s", exc)
    return _state_from_seed()


def save_state(state: dict[str, Any]) -> None:
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1, default=str), "utf-8")
    tmp.replace(path)


def _paper_kline(symbol: str, *, force: bool = True) -> list[list[Any]]:
    """K-line fetch seam (monkeypatched in tests)."""

    from .market import get_kline

    return get_kline(symbol, days=40, force=force)


def _limit_pct_for(symbol: str) -> float:
    row = _UNIVERSE_BY_SYMBOL.get(symbol) or {}
    return _limit_pct(row)


def _paper_stats(trades: list[dict[str, Any]], key: str) -> dict[str, Any]:
    vals: list[float] = []
    for t in trades:
        if t.get("status") == "closed" and t.get(key) is not None:
            try:
                vals.append(float(t[key]))
            except (TypeError, ValueError):
                pass
    if not vals:
        return {"n": 0, "avg_pct": None, "win_rate_pct": None, "worst_pct": None}
    return {
        "n": len(vals),
        "avg_pct": round(sum(vals) / len(vals), 3),
        "win_rate_pct": round(100.0 * sum(1 for v in vals if v > 0) / len(vals), 1),
        "worst_pct": round(min(vals), 3),
    }


def paper_summary(state: dict[str, Any]) -> dict[str, Any]:
    trades = [t for t in (state.get("paper_trades") or []) if isinstance(t, dict)]
    closed = [t for t in trades if t.get("status") == "closed"]
    by = {s: sum(1 for t in trades if t.get("status") == s) for s in ("pending_entry", "entered", "closed", "blocked")}
    return {
        "kind": "event_level_forward_paper",
        "note": "前瞻信号逐笔记账（非复利、非完整组合净值）；entry=T+1开盘、exit=T+2收盘/跌停次开；未成交按blocked处理。",
        "total": len(trades),
        "states": by,
        "closed_n": len(closed),
        "net_10w": _paper_stats(trades, "net_10w_pct"),
        "net_1w": _paper_stats(trades, "net_1w_pct"),
        "gross": _paper_stats(trades, "gross_pct"),
        "recent": [
            {k: t.get(k) for k in ("id", "symbol", "name", "source", "signal_date", "entry_session", "exit_session", "status", "entry_open", "exit_price", "gross_pct", "net_10w_pct", "blocked_reason")}
            for t in trades[-15:]
        ],
    }


def update_paper_trades(state: dict[str, Any], trade_date: str) -> None:
    """Update open forward-paper signals from completed K-lines. Never sends orders."""

    trades = [t for t in (state.get("paper_trades") or []) if isinstance(t, dict)]
    if not trades:
        return
    kline_cache: dict[str, list[list[Any]]] = {}
    for t in trades:
        if t.get("status") not in {"pending_entry", "entered"}:
            continue
        entry_session = str(t.get("entry_session") or "")
        exit_session = str(t.get("exit_session") or "")
        if not entry_session or trade_date < entry_session:
            continue
        sym = str(t.get("symbol") or "")
        if not sym:
            continue
        try:
            if sym not in kline_cache:
                kline_cache[sym] = _paper_kline(sym, force=True)
            rows = kline_cache[sym]
        except Exception as exc:  # noqa: BLE001
            t["data_error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
            continue
        by_date = {str(r[0])[:10]: r for r in rows if len(r) >= 6}
        dates = sorted(by_date)
        if t.get("status") == "pending_entry":
            er = by_date.get(entry_session)
            if er is None:
                if trade_date > entry_session:
                    t["status"] = "blocked"
                    t["blocked_reason"] = "entry_bar_missing_or_suspended"
                continue
            idx = dates.index(entry_session)
            if idx == 0:
                t["data_error"] = "missing_prev_close_for_entry"
                continue
            prev_close = float(by_date[dates[idx - 1]][2] or 0)
            entry_open = float(er[1] or 0)
            volume = float(er[5] or 0)
            if entry_open <= 0 or volume <= 0:
                t["status"] = "blocked"
                t["blocked_reason"] = "no_trade_or_suspended_open"
                continue
            limit = _limit_pct_for(sym)
            if prev_close > 0 and entry_open >= prev_close * (1.0 + limit / 100.0 - 0.002):
                t["status"] = "blocked"
                t["blocked_reason"] = "open_limit_up_unbuyable"
                continue
            t["status"] = "entered"
            t["entry_open"] = round(entry_open, 3)
            t["entry_prev_close"] = round(prev_close, 3)
        if t.get("status") == "entered" and exit_session and trade_date >= exit_session:
            xr = by_date.get(exit_session)
            if xr is None:
                continue
            idx = dates.index(exit_session)
            if idx == 0:
                t["data_error"] = "missing_prev_close_for_exit"
                continue
            prev_exit_close = float(by_date[dates[idx - 1]][2] or 0)
            exit_close = float(xr[2] or 0)
            exit_price = exit_close
            exit_date = exit_session
            limit = _limit_pct_for(sym)
            if prev_exit_close > 0 and exit_close <= prev_exit_close * (1.0 - limit / 100.0 + 0.002):
                # sealed limit-down at T+2 close -> defer to next available open (research r_oc1)
                if idx + 1 >= len(dates):
                    continue
                next_row = by_date[dates[idx + 1]]
                exit_price = float(next_row[1] or 0)
                exit_date = dates[idx + 1]
                if exit_price <= 0:
                    continue
            entry_open = float(t.get("entry_open") or 0)
            if entry_open <= 0:
                continue
            gross = (exit_price / entry_open - 1.0) * 100.0
            t["status"] = "closed"
            t["exit_price"] = round(exit_price, 3)
            t["exit_date"] = exit_date
            t["gross_pct"] = round(gross, 3)
            t["net_10w_pct"] = round(gross - 0.302, 3)
            t["net_1w_pct"] = round(gross - 0.752, 3) if entry_open * 100.0 <= 2000.0 else None
            t["closed_at"] = trade_date
    state["paper_trades"] = trades[-PAPER_MAX_TRADES:]


def update_from_market(universe: list[dict[str, Any]], short_term: dict[str, Any]) -> dict[str, Any]:
    """Update the frozen-universe n_lu history/snapshot from a CLOSED market refresh."""

    state = load_state()
    meta = (short_term or {}).get("meta") or {}
    if meta.get("error") or not isinstance((short_term or {}).get("limit_up"), list):
        # Data-source failure: keep the last closed state instead of zeroing boards/streaks.
        state["intraday_note"] = "涨停池数据不可用，保留上次状态"
        return state
    trade_date = str(meta.get("trade_date") or "")
    if not trade_date:
        snap_date = str((state.get("snapshot") or {}).get("date") or "")
        if snap_date:
            trade_date = next_trading_day(snap_date)
        else:
            return state
    if meta.get("is_intraday") or str(meta.get("market_state") or "closed") not in {"closed", "after_close", "post_close"}:
        # Never pretend an intraday snapshot is the final close. Keep the last closed state.
        state["intraday_note"] = "盘中不更新；以收盘后快照为准"
        return state
    hist = state.setdefault("history", [])
    last = hist[-1] if hist else None
    if last and trade_date < str(last.get("date") or ""):
        return state
    n_lu = _count_limit_up(universe)
    high_rows = _high_rows_from_short_term(short_term)
    # If the limit-up pool is unavailable, only update n_lu when we have a closed full snapshot;
    # do not wipe high-board rows to zero on a data-source failure.
    if trade_date == (last or {}).get("date"):
        snap = state.get("snapshot") or {}
        if high_rows or not snap.get("rows"):
            snap = {"date": trade_date, "max_streak": max([int(r.get("boards") or 0) for r in high_rows], default=0), "rows": high_rows}
            state["snapshot"] = snap
            if n_lu or not snap.get("rows"):
                last["n_lu"] = int(n_lu)
    else:
        hist.append({"date": trade_date, "n_lu": int(n_lu), "max_streak": max([int(r.get("boards") or 0) for r in high_rows], default=0)})
        state["history"] = hist[-HISTORY_KEEP:]
        state["snapshot"] = {
            "date": trade_date,
            "max_streak": max([int(r.get("boards") or 0) for r in high_rows], default=0),
            "rows": high_rows,
        }
    state["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    _recompute(state)
    try:
        update_paper_trades(state, trade_date)
    except Exception as exc:  # noqa: BLE001
        LOG.warning("high_board paper update skipped: %s", exc)
        state["paper_error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
    try:
        save_state(state)
    except Exception as exc:  # noqa: BLE001
        LOG.warning("high_board state save failed: %s", exc)
    return state


def public_status(state: dict[str, Any] | None = None) -> dict[str, Any]:
    state = state or load_state()
    return {
        "version": MODEL_VERSION,
        "name": seed.EVIDENCE.get("name"),
        "status": "paper_only",
        "as_of": state.get("signal_date"),
        "signal_date": state.get("signal_date"),
        "next_session": state.get("next_session"),
        "heat": state.get("heat") or {},
        "max_streak": state.get("max_streak"),
        "prev_max_streak": state.get("prev_max_streak"),
        "w1_count": state.get("w1_count", 0),
        "w2_count": state.get("w2_count", 0),
        "plans": state.get("plans") or [],
        "paper": paper_summary(state),
        "evidence": seed.EVIDENCE,
        "history_tail": state.get("history_tail") or [],
        "updated_at": state.get("updated_at"),
        "intraday_note": state.get("intraday_note"),
        "disclaimer": DISCLAIMER,
        "auto_order": False,
        "data_note": "冻结800只研究样本；n_lu由收盘快照按涨跌幅阈值估算并滚动更新；涨停池缺失时不覆盖历史。",
    }
