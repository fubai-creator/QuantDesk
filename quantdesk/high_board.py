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
                "entry_rule": "T+1 开盘买入（开盘涨停/一字/停牌不买；高开>7%硬不追）",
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
        "evidence": seed.EVIDENCE,
        "history_tail": state.get("history_tail") or [],
        "updated_at": state.get("updated_at"),
        "intraday_note": state.get("intraday_note"),
        "disclaimer": DISCLAIMER,
        "auto_order": False,
        "data_note": "冻结800只研究样本；n_lu由收盘快照按涨跌幅阈值估算并滚动更新；涨停池缺失时不覆盖历史。",
    }
