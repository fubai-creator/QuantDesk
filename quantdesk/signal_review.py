"""Forward check for the system's persisted trial candidates (``signals`` table).

The multi-factor model ranks research quality; it does **not** predict next-day
returns.  This module makes that explicit by measuring what actually happened
after every recorded ``trial_candidate`` signal:

* entry: next session open (same-day open for pre-open signals);
* exit: entry-day close (``T+1 开→收``) and, when available, the close of the
  session after entry (2-day hold);
* duplicate snapshots of the same symbol for the same entry session count once
  (the last signal before the entry session wins);
* the product's chase discipline is applied: next-open gap > 5% or a limit-up
  open is recorded but excluded from the headline "disciplined" sample;
* no fees/slippage are deducted — actual trading results would be lower.

The sample is expected to be small.  The payload therefore always carries the
number of independent signals, the number of evaluable entry sessions, and an
explicit "insufficient sample" verdict; it must never be presented as proof that
the strategy works or as a promise of future returns.
"""
from __future__ import annotations

import json
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

from . import config, db
from .market import get_kline, iso_now, now_cn
from .trading_calendar import next_trading_day

SIGNAL_REVIEW_VERSION = "1.0"
HIGH_SCORE_VERSION = "1.2"
GAP_LIMIT_PCT = 5.0
GAP_HARD_PCT = 7.0
# A-share T+1: buying at the entry open means the earliest sellable exit is the
# next session (entry open -> next close).  T+1 open->close is only a
# descriptive entry-day move.  Show gross and cost-adjusted (10万/1万) figures.
ROUND_TRIP_COST_10W_PCT = 0.30
ROUND_TRIP_COST_1W_PCT = 0.60
MIN_REVIEW_SAMPLE = 30
MIN_REVIEW_DAYS = 10
# A daily entry session is only comparable when enough of its high-score rows
# actually have an entry-day bar.  At 2026-12-31 15:06 only 1 of 60 symbols had
# been refreshed by the public kline endpoint; treating that one +18.68% row as
# a settled day would make the entire scorecard look wildly positive.
HIGH_SCORE_MIN_DAY_COVERAGE = 0.8
HIGH_SCORE_PARTIAL_RETRY_SEC = 600
COST_NOTE = (
    "以上收益为毛口径、未扣费。按本终端回测成本假设（佣金万三、最低5元/笔；卖出印花税0.05%；滑点双边0.07%），"
    "10万元账户往返约0.25%–0.30%，1万元账户若单仓2–3千元则约0.5%–0.7%；本页净口径按10万元往返0.30%、1万元往返0.60%估算。"
    "实际结果会明显低于未扣费数字。"
)
METHOD_NOTE = (
    "口径：signals 表中 action=trial_candidate 的系统试错候选；以信号信息时点（market_fetched_at，缺失时用 created_at）判断入场日；"
    "同一入场交易日+同一标的只计一次（取入场前最后一条信号）。"
    "入场=信号后的下一个交易日开盘价（盘前信号按当日开盘）；T+1=入场日开→收（仅描述入场日走势；A股T+1下当日买入不能当日卖出，不是可实现收益）；"
    "最早可实现口径=入场日开→次日收（2日）；同时展示毛收益与按10万/1万往返成本估算的净收益。"
    "高开>5%或开盘涨停按保守纪律视为不追、不计入主统计（仍保留在明细）；高开>7%为跨样本更硬的不追阈值。"
    "主统计是“次日开盘可买”口径；同时单列“开盘落在计划区间内”的子样本，因为 action_plan 的区间上沿通常只比参考价高约2%。"
)
DISCLAIMER = (
    "以上是对已发生信号的描述性核对，不是收益预测，也不能证明选股策略有效；"
    "T+1开→收不是A股可实现收益（最早T+2收盘卖出）；样本量、市场环境、行业与风格暴露都会影响结果。"
    "历史样本不代表未来收益，不构成投资建议或收益保证。"
)


def _f(value: Any) -> float | None:
    try:
        if value is None:
            return None
        n = float(value)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


def _limit_pct(code: str) -> float:
    """Approximate daily price limit (main board 10%, ChiNext/STAR 20%)."""

    c = str(code or "").zfill(6)
    if c.startswith(("300", "301", "688", "689")):
        return 20.0
    if c.startswith(("8", "4")):
        return 30.0
    return 10.0


def _parse_dt(raw: str) -> datetime:
    dt = datetime.fromisoformat(str(raw))
    if dt.tzinfo is None:
        tz = now_cn().tzinfo
        dt = dt.replace(tzinfo=tz)
    return dt


def entry_session_for(signal_at: str, sessions: list[str]) -> str | None:
    """Next executable session for a signal timestamp.

    Signals created before 09:30 on a trading day can still be executed at that
    day's open; every other signal enters at the next session's open.  Weekend
    and holiday signals map to the next session.
    """

    if not sessions:
        return None
    try:
        dt = _parse_dt(signal_at)
    except (TypeError, ValueError):
        return None
    day = dt.date().isoformat()
    minutes = dt.hour * 60 + dt.minute
    if day in sessions and minutes < 9 * 60 + 30:
        return day
    for s in sessions:
        if s > day:
            return s
    # No later session in the calendar yet: infer the next trading day
    # (weekend + known exchange holidays) so after-close signals are still
    # counted as pending under the right session, e.g. 2026-12-31 -> 2027-01-04
    # (2027-01-01 is a Friday holiday).  Real sessions replace this estimate
    # as soon as the exchange calendar bars arrive.
    try:
        d = datetime.fromisoformat(f"{day}T12:00:00")
    except ValueError:
        return None
    return next_trading_day(d)


def _signal_info_at(row: dict[str, Any]) -> str:
    """Information time of a signal.

    ``created_at`` is the database write time and can lag ``market_fetched_at`` by
    several minutes; a 09:25 pre-open signal written at 09:35 must still map to
    that day's open.  Prefer the market snapshot time when available.
    """

    return str(row.get("market_fetched_at") or row.get("created_at") or "")


def _row_owner(row: dict[str, Any]) -> str:
    """Owner user id from v3.9.6 ``plan_json._meta``; empty for legacy mixed rows."""

    try:
        plan = json.loads(row.get("plan_json") or "{}")
        meta = plan.get("_meta") if isinstance(plan, dict) else None
        return str((meta or {}).get("user_id") or "") if isinstance(meta, dict) else ""
    except (TypeError, ValueError):
        return ""


def _dedupe_events(rows: list[dict[str, Any]], sessions: list[str]) -> list[dict[str, Any]]:
    """Keep the last signal per (entry_session, symbol) so repeated snapshots are one event."""

    picked: dict[tuple[str, str], dict[str, Any]] = {}
    for r in rows:
        info_at = _signal_info_at(r)
        entry = entry_session_for(info_at, sessions)
        if not entry:
            continue
        key = (entry, str(r.get("symbol") or ""))
        old = picked.get(key)
        if old is None or info_at >= _signal_info_at(old) or (info_at == _signal_info_at(old) and str(r.get("created_at") or "") >= str(old.get("created_at") or "")):
            picked[key] = r
    return [picked[k] for k in sorted(picked)]


def _stats(rows: list[dict[str, Any]], field: str) -> dict[str, Any]:
    vals = [x[field] for x in rows if _f(x.get(field)) is not None]
    return _stats_from_values([float(v) for v in vals])


def _stats_from_values(vals: list[float]) -> dict[str, Any]:
    if not vals:
        return {"n": 0, "win_rate_pct": None, "avg_pct": None, "median_pct": None, "worst_pct": None, "best_pct": None, "big_loss_rate_pct": None}
    vals = sorted(vals)
    wins = sum(1 for v in vals if v > 0)
    n = len(vals)
    mid = vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2.0
    return {
        "n": n,
        "win_rate_pct": round(wins / n * 100.0, 1),
        "avg_pct": round(sum(vals) / n, 2),
        "median_pct": round(mid, 2),
        "worst_pct": round(vals[0], 2),
        "best_pct": round(vals[-1], 2),
        "big_loss_rate_pct": round(sum(1 for v in vals if v <= -5.0) / n * 100.0, 1),
    }


def _stats_net(rows: list[dict[str, Any]], field: str, cost_pct: float) -> dict[str, Any]:
    """Stats after subtracting an approximate round-trip cost from each return."""

    vals = [float(v) - cost_pct for v in (x.get(field) for x in rows) if _f(v) is not None]
    return _stats_from_values(vals)


def _empty_payload(reason: str, now: str) -> dict[str, Any]:
    return {
        "available": False,
        "reason": reason,
        "generated_at": now,
        "version": SIGNAL_REVIEW_VERSION,
        "method": METHOD_NOTE,
        "cost_note": COST_NOTE,
        "disclaimer": DISCLAIMER,
        "coverage": {},
        "summary": {},
        "by_entry_date": [],
        "rows": [],
    }


def _load_bars(symbols: list[str], *, force_fetch: bool = False) -> tuple[list[str], dict[str, dict[str, list[Any]]]]:
    """Load index trading calendar and per-symbol daily bars (read-through local cache)."""

    index_rows = get_kline("sh000300", days=520, force=force_fetch)
    sessions = [str(r[0]) for r in index_rows if r and len(r) >= 6]
    return sessions, _load_symbol_bars(symbols, force_fetch=force_fetch)


def _load_symbol_bars(symbols: list[str], *, force_fetch: bool = False) -> dict[str, dict[str, list[Any]]]:
    bars: dict[str, dict[str, list[Any]]] = {}
    unique = [s for s in dict.fromkeys(symbols) if s]

    def load_one(sym: str) -> tuple[str, dict[str, list[Any]]]:
        try:
            rows = get_kline(sym, days=520, force=force_fetch)
        except Exception:  # noqa: BLE001
            rows = []
        return sym, {str(r[0]): r for r in rows if r and len(r) >= 6}

    if len(unique) <= 1:
        for sym in unique:
            s, b = load_one(sym)
            bars[s] = b
    else:
        # The full force refresh used to fetch 60 high-score symbols serially
        # (~2 minutes at 19:34); bounded concurrency keeps the post-close
        # retry practical without flooding the public kline endpoint.
        with ThreadPoolExecutor(max_workers=min(8, len(unique))) as pool:
            for s, b in pool.map(load_one, unique):
                bars[s] = b
    return bars


def _spearman(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None

    def rank(vals: list[float]) -> list[float]:
        order = sorted(range(n), key=lambda i: vals[i])
        out = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and vals[order[j + 1]] == vals[order[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                out[order[k]] = avg
            i = j + 1
        return out

    rx, ry = rank(xs), rank(ys)
    mx, my = sum(rx) / n, sum(ry) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx)
    vy = sum((b - my) ** 2 for b in ry)
    if vx <= 0 or vy <= 0:
        return None
    return cov / math.sqrt(vx * vy)


def _cache_path():
    return config.DATA_DIR / "forward_check_cache.json"


def _read_forward_cache() -> dict[str, Any] | None:
    try:
        path = _cache_path()
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_forward_cache(payload: dict[str, Any]) -> None:
    try:
        path = _cache_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        tmp.replace(path)
    except (OSError, ValueError, TypeError):
        pass


def _completed_sessions(*, force_fetch: bool = False, now_dt: datetime | None = None) -> list[str]:
    now_dt = now_dt or now_cn()
    index_rows = get_kline("sh000300", days=520, force=force_fetch)
    sessions = [str(r[0]) for r in index_rows if r and len(r) >= 6]
    if now_dt.weekday() < 5 and (now_dt.hour, now_dt.minute) < (15, 5):
        today = now_dt.date().isoformat()
        sessions = [s for s in sessions if s < today]
    return sessions


HIGH_SCORE_METHOD = (
    "高分池=每日最后一个 factor_snapshots 快照中的前60只（final_rank）；同一入场交易日+同一标的只计一次。"
    "入场=下一交易日开盘（盘前快照按当日开盘）；T+1=入场日开→收（仅描述入场日走势，A股T+1下当日买入不能当日卖出，不是可实现收益）；"
    "最早可实现=入场日开→次日收（2日）；同时展示毛收益与按10万/1万往返成本估算的净收益。"
    "只有样本覆盖达到 80% 的完整入场日才计入汇总；未补齐的入场日单独标注、不计入统计，数据齐全后自动重算。"
    "原始综合分Top5可能包含不可执行/过热标的；另列 execution_ok 可执行子集，按 action_score 的最终排名单独统计。"
    "rank IC=Spearman(final_score, T+1开→收)；单日 IC 不代表稳定预测力。"
)
HIGH_SCORE_DISCLAIMER = (
    "高分池前瞻仅用于核对“高分≠必涨”：样本只有很少几个入场日，T+1开→收不是可实现收益（最早T+2收盘卖出），"
    "收益会受市场 beta、行业与风格影响；净收益为按约0.30%/0.60%往返成本的近似值。"
    "历史结果不代表未来收益，不构成投资建议。"
)


def build_high_score_review(*, force_fetch: bool = False, sessions: list[str] | None = None, now: str | None = None) -> dict[str, Any]:
    """Descriptive forward returns for the daily top-60 factor snapshot pool.

    This directly address the user-visible question "do high scores go up?" without
    claiming that the score is a return forecast.  It uses only completed bars and
    counts repeated snapshots of the same symbol for the same entry session once.
    """

    now = now or iso_now()
    if sessions is None:
        sessions = _completed_sessions(force_fetch=force_fetch)
    base = {
        "available": False,
        "version": HIGH_SCORE_VERSION,
        "generated_at": now,
        "as_of": sessions[-1] if sessions else None,
        "method": HIGH_SCORE_METHOD,
        "disclaimer": HIGH_SCORE_DISCLAIMER,
        "cost_note": COST_NOTE,
        "gap_limit_pct": GAP_LIMIT_PCT,
        "gap_hard_pct": GAP_HARD_PCT,
        "round_trip_cost_10w_pct": ROUND_TRIP_COST_10W_PCT,
        "round_trip_cost_1w_pct": ROUND_TRIP_COST_1W_PCT,
        "coverage": {},
        "summary": {},
        "by_entry_date": [],
        "rows": [],
    }
    if not sessions:
        base["reason"] = "尚无已完成收盘的交易日数据，暂时无法核对高分池。"
        return base
    with db.read_conn() as conn:
        snaps = [dict(r) for r in conn.execute(
            "SELECT snapshot_at,symbol,name,final_rank,final_score,execution_ok,selected "
            "FROM factor_snapshots ORDER BY snapshot_at"
        ).fetchall()]
    if not snaps:
        base["reason"] = "尚无 factor_snapshots 高分池快照；收盘刷新后会自动写入。"
        return base

    all_snaps = snaps
    # Use only the last snapshot of each calendar day: intraday snapshots rotate
    # candidates, and pooling every intraday snapshot would invent a much larger
    # "top-60 pool" than the user ever saw at any one time.
    last_by_day: dict[str, str] = {}
    for r in all_snaps:
        info = str(r.get("snapshot_at") or "")
        day = info[:10]
        if day and (day not in last_by_day or info > last_by_day[day]):
            last_by_day[day] = info
    snaps = [r for r in all_snaps if str(r.get("snapshot_at") or "") == last_by_day.get(str(r.get("snapshot_at") or "")[:10])]

    picked: dict[tuple[str, str], tuple[str, dict[str, Any]]] = {}
    for r in snaps:
        info = str(r.get("snapshot_at") or "")
        entry = entry_session_for(info, sessions)
        if not entry:
            continue
        key = (entry, str(r.get("symbol") or ""))
        old = picked.get(key)
        if old is None or info >= old[0]:
            picked[key] = (info, r)
    events = [{"entry": k[0], "info": v[0], "snap": v[1]} for k, v in sorted(picked.items())]
    if not events:
        base["reason"] = "当前快照尚未映射到入场交易日。"
        return base

    symbols = sorted({str(e["snap"].get("symbol") or "") for e in events if e["snap"].get("symbol")})
    bars = _load_symbol_bars(symbols, force_fetch=force_fetch)
    rows: list[dict[str, Any]] = []
    for e in events:
        r = e["snap"]
        sym = str(r.get("symbol") or "")
        entry = e["entry"]
        info = e["info"]
        code = sym[2:] if sym[:2] in {"sh", "sz", "bj"} else sym
        row = {
            "entry_date": entry,
            "snapshot_at": info,
            "symbol": sym,
            "code": code,
            "name": r.get("name") or "",
            "score": _f(r.get("final_score")),
            "rank": int(r["final_rank"]) if r.get("final_rank") is not None else None,
            "execution_ok": bool(r.get("execution_ok")),
            "status": "pending",
        }
        b = bars.get(sym, {})
        idx = sessions.index(entry) if entry in sessions else -1
        if idx < 0:
            row["status"] = "pending" if entry > sessions[-1] else "no_session"
            rows.append(row)
            continue
        if entry not in b:
            row["status"] = "pending_data"
            rows.append(row)
            continue
        bar = b[entry]
        open_px, close_px = _f(bar[1]), _f(bar[2])
        if open_px is None or close_px is None or open_px <= 0:
            row["status"] = "pending_data"
            rows.append(row)
            continue
        prev_s = sessions[idx - 1] if idx > 0 else None
        prev_close = _f(b[prev_s][2]) if prev_s and prev_s in b else None
        gap = ((open_px / prev_close - 1.0) * 100.0) if prev_close and prev_close > 0 else None
        limit_pct = _limit_pct(code)
        limit_up_open = bool(prev_close and open_px >= prev_close * (1.0 + limit_pct / 100.0 - 0.002))
        next_s = sessions[idx + 1] if idx + 1 < len(sessions) else None
        d2_close = _f(b[next_s][2]) if next_s and next_s in b else None
        row.update({
            "entry_open": round(open_px, 3),
            "entry_close": round(close_px, 3),
            "prev_close": round(prev_close, 3) if prev_close else None,
            "gap_pct": round(gap, 2) if gap is not None else None,
            "t1_pct": round((close_px / open_px - 1.0) * 100.0, 2),
            "t2_pct": round((d2_close / open_px - 1.0) * 100.0, 2) if d2_close else None,
            "t2_session": next_s,
            "gap_too_high": bool(gap is not None and gap > GAP_LIMIT_PCT),
            "gap_gt7": bool(gap is not None and gap > GAP_HARD_PCT),
            "limit_up_open": limit_up_open,
            "status": "done",
        })
        rows.append(row)

    done = [x for x in rows if x.get("status") == "done"]
    all_entry_days = sorted({x["entry_date"] for x in rows if x.get("entry_date")})

    # A day is comparable only when its snapshot rows actually have entry-session
    # bars.  Partial days are kept visible for diagnostics but never enter the
    # headline statistics; otherwise one early-refreshed stock (+18.68%) would
    # masquerade as a whole trading day's high-score performance.
    day_status: dict[str, str] = {}
    for d in all_entry_days:
        day_rows = [x for x in rows if x.get("entry_date") == d]
        day_done = [x for x in day_rows if x.get("status") == "done"]
        required = max(1, math.ceil(len(day_rows) * HIGH_SCORE_MIN_DAY_COVERAGE))
        if day_done and len(day_done) >= required:
            day_status[d] = "settled"
        elif day_done:
            day_status[d] = "partial"
        else:
            day_status[d] = "pending"
    settled_days = [d for d in all_entry_days if day_status[d] == "settled"]
    partial_days = [d for d in all_entry_days if day_status[d] == "partial"]
    entry_days = settled_days
    done_settled = [x for x in done if x.get("entry_date") in settled_days]
    pending_all = [
        x for x in rows
        if x.get("entry_date") in partial_days or x.get("status") in {"pending", "pending_data"}
    ]
    pending_data = [x for x in rows if x.get("status") == "pending_data"]

    def top(rs: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
        return [x for x in rs if x.get("rank") is not None and x["rank"] <= n]

    def by_rank(rs: list[dict[str, Any]], lo: int, hi: int) -> list[dict[str, Any]]:
        return [x for x in rs if x.get("rank") is not None and lo <= x["rank"] <= hi]

    def by_score(rs: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
        return sorted([x for x in rs if x.get("score") is not None], key=lambda x: (-float(x["score"]), x.get("rank") or 999))[:n]

    def top_score_per_day(rs: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for d in sorted({x.get("entry_date") for x in rs if x.get("entry_date")}):
            out.extend(by_score([x for x in rs if x.get("entry_date") == d], n))
        return out

    def top_exec_per_day(rs: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
        """Top-n executable names per day, ordered by the persisted action_score rank."""

        out: list[dict[str, Any]] = []
        for d in sorted({x.get("entry_date") for x in rs if x.get("entry_date")}):
            day = [x for x in rs if x.get("entry_date") == d and x.get("rank") is not None]
            out.extend(sorted(day, key=lambda x: (x.get("rank") or 999))[:n])
        return out

    day_stats: list[dict[str, Any]] = []
    ics: list[float] = []
    exec_ics: list[float] = []
    for d in all_entry_days:
        day_rows = [x for x in rows if x.get("entry_date") == d]
        all_done = [x for x in day_rows if x.get("status") == "done"]
        settled = day_status[d] == "settled"
        dd = all_done if settled else []
        s = _stats(dd, "t1_pct")
        st5 = _stats(top(dd, 5), "t1_pct")
        st10 = _stats(top(dd, 10), "t1_pct")
        st5s = _stats(by_score(dd, 5), "t1_pct")
        st10s = _stats(by_score(dd, 10), "t1_pct")
        ex = [x for x in dd if x.get("execution_ok")]
        ex5 = _stats(sorted([x for x in ex if x.get("rank") is not None], key=lambda x: (x.get("rank") or 999))[:5], "t1_pct")
        ex5s = _stats(by_score(ex, 5), "t1_pct")
        ex_stats = _stats(ex, "t1_pct")
        ic = None
        exec_ic = None
        if settled:
            ic_rows = [x for x in dd if x.get("score") is not None and x.get("t1_pct") is not None]
            ic = _spearman([float(x["score"]) for x in ic_rows], [float(x["t1_pct"]) for x in ic_rows])
            if ic is not None:
                ics.append(ic)
            ex_ic_rows = [x for x in ex if x.get("score") is not None and x.get("t1_pct") is not None]
            if len(ex_ic_rows) >= 3:
                exec_ic = _spearman([float(x["score"]) for x in ex_ic_rows], [float(x["t1_pct"]) for x in ex_ic_rows])
                if exec_ic is not None:
                    exec_ics.append(exec_ic)
        pending_in_day = len(day_rows) if not settled else sum(1 for x in day_rows if x.get("status") == "pending_data")
        day_stats.append({
            "entry_date": d,
            "status": day_status[d],
            "included_in_summary": settled,
            "raw_n": len(all_done),
            "execution_ok_n": len(ex),
            "n": s["n"],
            "avg_pct": s["avg_pct"],
            "median_pct": s["median_pct"],
            "win_rate_pct": s["win_rate_pct"],
            "worst_pct": s["worst_pct"],
            "top5_avg_pct": st5["avg_pct"],
            "top10_avg_pct": st10["avg_pct"],
            "top5_score_avg_pct": st5s["avg_pct"],
            "top10_score_avg_pct": st10s["avg_pct"],
            "exec_avg_pct": ex_stats["avg_pct"],
            "exec_win_rate_pct": ex_stats["win_rate_pct"],
            "exec_top5_avg_pct": ex5["avg_pct"],
            "exec_top5_score_avg_pct": ex5s["avg_pct"],
            "rank_ic": round(ic, 3) if ic is not None else None,
            "exec_rank_ic": round(exec_ic, 3) if exec_ic is not None else None,
            "t2": _stats(dd, "t2_pct"),
            "t2_net_10w": _stats_net(dd, "t2_pct", ROUND_TRIP_COST_10W_PCT),
            "t2_net_1w": _stats_net(dd, "t2_pct", ROUND_TRIP_COST_1W_PCT),
            "gap_skipped": sum(1 for x in dd if x.get("gap_too_high") or x.get("limit_up_open")),
            "gap_gt7_skipped": sum(1 for x in dd if x.get("gap_gt7") or x.get("limit_up_open")),
            "pending": pending_in_day,
            "all_rows": len(day_rows),
        })

    ic_mean = round(sum(ics) / len(ics), 3) if ics else None
    exec_ic_mean = round(sum(exec_ics) / len(exec_ics), 3) if exec_ics else None
    t1_all = _stats(done_settled, "t1_pct")
    t2_all = _stats(done_settled, "t2_pct")
    t2_net_10w = _stats_net(done_settled, "t2_pct", ROUND_TRIP_COST_10W_PCT)
    t2_net_1w = _stats_net(done_settled, "t2_pct", ROUND_TRIP_COST_1W_PCT)
    top5 = _stats(top(done_settled, 5), "t1_pct")
    top10 = _stats(top(done_settled, 10), "t1_pct")
    top5_score = _stats(top_score_per_day(done_settled, 5), "t1_pct")
    top10_score = _stats(top_score_per_day(done_settled, 10), "t1_pct")
    r21_40 = _stats(by_rank(done_settled, 21, 40), "t1_pct")
    score80 = _stats([x for x in done_settled if (x.get("score") or 0) >= 80], "t1_pct")
    exec_done = [x for x in done_settled if x.get("execution_ok")]
    exec_ok = _stats(exec_done, "t1_pct")
    exec_top5 = _stats(top_exec_per_day(exec_done, 5), "t1_pct")
    exec_top5_score = _stats(top_score_per_day(exec_done, 5), "t1_pct")
    exec_t2 = _stats(exec_done, "t2_pct")
    exec_t2_net_10w = _stats_net(exec_done, "t2_pct", ROUND_TRIP_COST_10W_PCT)
    exec_t2_net_1w = _stats_net(exec_done, "t2_pct", ROUND_TRIP_COST_1W_PCT)
    not_ok = _stats([x for x in done_settled if not x.get("execution_ok")], "t1_pct")
    gap_le5 = _stats([x for x in done_settled if not (x.get("gap_too_high") or x.get("limit_up_open"))], "t1_pct")
    gap_gt5 = _stats([x for x in done_settled if x.get("gap_too_high") or x.get("limit_up_open")], "t1_pct")
    gap_le7 = _stats([x for x in done_settled if not (x.get("gap_gt7") or x.get("limit_up_open"))], "t1_pct")
    gap_gt7 = _stats([x for x in done_settled if x.get("gap_gt7") or x.get("limit_up_open")], "t1_pct")
    enough = bool(t1_all["n"] >= 120 and len(entry_days) >= 10)
    partial_txt = ""
    if partial_days:
        parts = []
        for d in partial_days:
            day_rows = [x for x in rows if x.get("entry_date") == d]
            raw_n = sum(1 for x in day_rows if x.get("status") == "done")
            parts.append(f"{d}（{raw_n}/{len(day_rows)}）")
        partial_txt = f"另有 {len(partial_days)} 个入场日数据不完整：{'、'.join(parts)}，未计入统计，待数据补齐后自动重算。"
    if t1_all["n"] <= 0:
        verdict = "高分池信号还没有数据完整的入场日；请等待收盘数据补齐后再核对。" + partial_txt
    else:
        bits = []
        for d in day_stats:
            if d["included_in_summary"] and d["n"] > 0:
                top5_txt = "—" if d["top5_score_avg_pct"] is None else f"{d['top5_score_avg_pct']:+.2f}%"
                ex5_txt = "—" if d["exec_top5_avg_pct"] is None else f"{d['exec_top5_avg_pct']:+.2f}%"
                bits.append(f"{d['entry_date']} 全体{d['avg_pct']:+.2f}% / 可执行Top5 {ex5_txt} / 原始综合分Top5 {top5_txt} / 胜率{d['win_rate_pct']:.1f}%")
        exec_note = ""
        if done_settled:
            exec_note = (
                f"可执行子集按 execution_ok 过滤（{len(exec_done)}/{len(done_settled)} 个事件），可执行Top5按 action_score 排名；"
                "原始综合分Top5可能包含不可执行/过热标的。入场日开→收仅为描述性走势，A股T+1下最早可实现为次日（T+2）收盘；"
                "扣费后净收益见 summary.t2_net_10w / t2_net_1w。"
            )
        verdict = (
            "；".join(bits)
            + f"。{len(entry_days)} 个可评估入场日、{t1_all['n']} 个独立高分样本，rank IC 均值 "
            + (f"{ic_mean:+.3f}" if ic_mean is not None else "—")
            + "；Top5 并非稳定跑赢全体，高分池不是涨幅保证。样本不足以证明选股 alpha，需继续积累。"
            + exec_note
            + partial_txt
        )
    summary = {
        "t1": t1_all,
        "t2": t2_all,
        "t2_net_10w": t2_net_10w,
        "t2_net_1w": t2_net_1w,
        "top5": top5,
        "top10": top10,
        "top5_score": top5_score,
        "top10_score": top10_score,
        "rank21_40": r21_40,
        "score_ge80": score80,
        "exec_top5": exec_top5,
        "exec_top5_score": exec_top5_score,
        "execution_ok": exec_ok,
        "execution_ok_t2": exec_t2,
        "execution_ok_t2_net_10w": exec_t2_net_10w,
        "execution_ok_t2_net_1w": exec_t2_net_1w,
        "not_execution_ok": not_ok,
        "gap_le5": gap_le5,
        "gap_gt5": gap_gt5,
        "gap_le7": gap_le7,
        "gap_gt7": gap_gt7,
        "rank_ic_mean": ic_mean,
        "rank_ic_by_day": {d["entry_date"]: d["rank_ic"] for d in day_stats if d["rank_ic"] is not None},
        "exec_rank_ic_mean": exec_ic_mean,
        "exec_rank_ic_by_day": {d["entry_date"]: d["exec_rank_ic"] for d in day_stats if d["exec_rank_ic"] is not None},
        "tone": "accumulating" if enough else "insufficient_sample",
        "sufficient_for_conclusion": enough,
        "verdict": verdict,
    }
    coverage = {
        "snapshot_rows": len(all_snaps),
        "last_snapshots_per_day": len(last_by_day),
        "snapshot_days": sorted(last_by_day),
        "unique_events": len(rows),
        "evaluated_t1": t1_all["n"],
        "evaluated_t2": t2_all["n"],
        "execution_ok_events": len(exec_done),
        "blocked_events": len(done_settled) - len(exec_done),
        "execution_ok_rows": sum(1 for x in rows if x.get("execution_ok")),
        "gap_gt7_events": sum(1 for x in done_settled if x.get("gap_gt7") or x.get("limit_up_open")),
        "pending": len(pending_all),
        "pending_data": len(pending_data),
        "entry_days": len(entry_days),
        "first_entry_date": entry_days[0] if entry_days else None,
        "last_entry_date": entry_days[-1] if entry_days else None,
        "partial_entry_days": partial_days,
        "pending_entry_days": [d for d in all_entry_days if day_status[d] == "pending"],
        "last_snapshot_at": snaps[-1].get("snapshot_at") if snaps else None,
    }
    rows.sort(key=lambda x: (str(x.get("entry_date") or ""), x.get("rank") if x.get("rank") is not None else 999), reverse=True)
    base.update({
        "available": True,
        "coverage": coverage,
        "summary": summary,
        "by_entry_date": list(reversed(day_stats)),
        "rows": rows,
    })
    return base


def _get_high_score(force_fetch: bool, sessions: list[str], now: str) -> dict[str, Any]:
    cached = None if force_fetch else _read_forward_cache()
    cached_hs = (cached or {}).get("high_score") or {}
    if cached_hs.get("available") and cached_hs.get("as_of") == sessions[-1] and cached_hs.get("version") == HIGH_SCORE_VERSION:
        cov = cached_hs.get("coverage") or {}
        partial = cov.get("partial_entry_days") or []
        pending_data = int(cov.get("pending_data") or 0)
        if not partial and not pending_data:
            return cached_hs
        # Reuse a recent partial result to keep page loads fast, but retry the
        # missing bars once the market has had time to publish them.  This is
        # exactly the 15:06-vs-19:30 gap that produced the 1/60 +18.68% artifact.
        age: float | None = None
        try:
            age = (_parse_dt(now) - _parse_dt(str(cached_hs.get("generated_at") or ""))).total_seconds()
        except (TypeError, ValueError):
            age = None
        if age is not None and age < HIGH_SCORE_PARTIAL_RETRY_SEC:
            return cached_hs
        force_fetch = True
    try:
        return build_high_score_review(force_fetch=force_fetch, sessions=sessions, now=now)
    except Exception as exc:  # noqa: BLE001
        return {
            "available": False,
            "reason": f"高分池前瞻核对暂不可用：{type(exc).__name__}: {exc}",
            "version": HIGH_SCORE_VERSION,
            "generated_at": now,
            "as_of": sessions[-1] if sessions else None,
            "method": HIGH_SCORE_METHOD,
            "disclaimer": HIGH_SCORE_DISCLAIMER,
            "coverage": {},
            "summary": {},
            "by_entry_date": [],
            "rows": [],
        }


def forward_cache_needs_retry(target_session: str | None = None) -> bool:
    """True when the persisted forward check still has missing/partial data.

    Used by the daily forward worker to retry after the public history endpoints
    have published the close (15:07 fetch was 1/60 for 2026-12-31; a 19:34
    force refresh had all 60).  No cache yet is not a retry case: the daily due
    trigger handles the initial build.
    """

    cached = _read_forward_cache()
    if not cached:
        return False
    last = str(cached.get("as_of") or "")
    if target_session and last < str(target_session):
        return True
    hs = cached.get("high_score") or {}
    cov = hs.get("coverage") or {}
    if hs and hs.get("version") not in (None, HIGH_SCORE_VERSION):
        return True
    if cov.get("partial_entry_days") or int(cov.get("pending_data") or 0) > 0:
        return True
    for row in cached.get("rows") or []:
        if row.get("status") == "pending_data" and (not last or str(row.get("entry_date") or "") <= last):
            return True
    return False


def _legacy_block(payload: dict[str, Any]) -> dict[str, Any]:
    keys = ("available", "scope", "as_of", "coverage", "summary", "by_entry_date", "rows", "method", "cost_note", "disclaimer")
    return {k: payload.get(k) for k in keys if k in payload}


def build_signal_review(*, force_fetch: bool = False, limit: int = 2000, user_id: str | None = None, _legacy_only: bool = False, _skip_high_score: bool = False) -> dict[str, Any]:
    """Compute the forward review from the DB and local daily-bar cache.

    Parameters
    ----------
    force_fetch:
        Refresh daily bars from Tencent.  Intended for the admin button and the
        daily background worker; ordinary page loads should use the cache.
    limit:
        Maximum number of raw signal rows to scan (most recent).
    """

    now = iso_now()
    with db.read_conn() as conn:
        rows_all = [dict(r) for r in conn.execute(
            "SELECT id,created_at,market_fetched_at,symbol,name,action,final_score,plan_json,status "
            "FROM signals WHERE action='trial_candidate' ORDER BY created_at DESC LIMIT ?",
            (int(limit),),
        ).fetchall()]
    # V3.9.6: signals are per-user now.  Legacy rows (no _meta.user_id) were written by
    # whichever account happened to hit a full-market request first; they are surfaced
    # separately and never counted in a specific user's own record.
    if _legacy_only:
        rows = [r for r in rows_all if not _row_owner(r)]
    elif user_id is not None:
        rows = [r for r in rows_all if _row_owner(r) == str(user_id)]
    else:
        rows = rows_all
    rows.sort(key=lambda x: str(x.get("created_at") or ""))
    if not rows:
        msg = "当前账号尚无专属系统试错候选记录；下一次收盘/刷新后系统会自动写入，并在下一交易日核对结果。" if user_id is not None else "尚无系统试错候选信号记录；下一次收盘/刷新后会自动写入。"
        base = _empty_payload(msg, now)
        base["scope"] = "legacy_mixed" if _legacy_only else ("user" if user_id is not None else "all")
        if not _legacy_only and not _skip_high_score:
            try:
                sessions0 = _completed_sessions(force_fetch=force_fetch)
            except Exception:  # noqa: BLE001
                sessions0 = []
            if sessions0:
                base["high_score"] = _get_high_score(force_fetch, sessions0, now)
                if user_id is not None:
                    try:
                        legacy = build_signal_review(force_fetch=False, user_id=user_id, _legacy_only=True, _skip_high_score=True)
                        if legacy.get("available"):
                            base["legacy"] = _legacy_block(legacy)
                    except Exception:  # noqa: BLE001
                        pass
        return base

    symbols = sorted({str(r.get("symbol") or "") for r in rows if r.get("symbol")})
    try:
        sessions, bars = _load_bars(symbols, force_fetch=force_fetch)
    except Exception as exc:  # noqa: BLE001
        return _empty_payload(f"交易日历读取失败：{type(exc).__name__}: {exc}", now)
    if not sessions:
        return _empty_payload("尚无可用交易日历，暂时无法核对前瞻表现。", now)

    # Never use today's in-progress bar as a completed entry/exit.  Before the
    # close (15:05) drop today's bar from the trading calendar; a signal that
    # would enter today simply stays "pending" until the session completes.
    now_dt = now_cn()
    completed_sessions = list(sessions)
    if now_dt.weekday() < 5 and (now_dt.hour, now_dt.minute) < (15, 5):
        today = now_dt.date().isoformat()
        completed_sessions = [s for s in sessions if s < today]
    sessions = completed_sessions
    if not sessions:
        return _empty_payload("尚无已完成收盘的交易日数据，暂时无法核对前瞻表现。", now)

    events = _dedupe_events(rows, sessions)
    out_rows: list[dict[str, Any]] = []
    for r in events:
        sym = str(r.get("symbol") or "")
        code = str(r.get("code") or (sym[2:] if sym[:2] in {"sh", "sz", "bj"} else sym))
        info_at = _signal_info_at(r)
        entry = entry_session_for(info_at, sessions) or ""
        plan: dict[str, Any] = {}
        try:
            plan = json.loads(r.get("plan_json") or "{}")
        except (TypeError, ValueError):
            plan = {}
        ref = _f(plan.get("reference_price"))
        entry_low = _f(plan.get("entry_low"))
        entry_high = _f(plan.get("entry_high"))
        max_chase = _f(plan.get("max_chase_pct"))
        base = {
            "entry_date": entry,
            "symbol": sym,
            "code": code,
            "name": r.get("name") or "",
            "signal_at": info_at,
            "signal_day": info_at[:10],
            "recorded_at": r.get("created_at"),
            "score": _f(r.get("final_score")),
            "reference_price": ref,
            "entry_low": entry_low,
            "entry_high": entry_high,
            "max_chase_pct": max_chase,
            "status": "pending",
        }
        b = bars.get(sym, {})
        idx = sessions.index(entry) if entry in sessions else -1
        if idx < 0:
            base["status"] = "pending" if entry and entry > sessions[-1] else "no_session"
            out_rows.append(base)
            continue
        if entry not in b:
            base["status"] = "pending_data"
            out_rows.append(base)
            continue
        bar = b[entry]
        open_px, close_px = _f(bar[1]), _f(bar[2])
        prev_session = sessions[idx - 1] if idx > 0 else None
        prev_bar = b.get(prev_session) if prev_session else None
        prev_close = _f(prev_bar[2]) if prev_bar else None
        if open_px is None or close_px is None or open_px <= 0:
            base["status"] = "pending_data"
            out_rows.append(base)
            continue
        gap = ((open_px / prev_close - 1.0) * 100.0) if prev_close and prev_close > 0 else None
        oc = (close_px / open_px - 1.0) * 100.0
        limit_pct = _limit_pct(code)
        limit_up_open = bool(prev_close and open_px >= prev_close * (1.0 + limit_pct / 100.0 - 0.002))
        gap_too_high = bool(gap is not None and gap > GAP_LIMIT_PCT)
        gap_gt7 = bool(gap is not None and gap > GAP_HARD_PCT)
        disciplined = not (limit_up_open or gap_too_high)
        # Two-day hold: close of the session after entry, relative to entry open.
        next_session = sessions[idx + 1] if idx + 1 < len(sessions) else None
        d2_close = _f(b[next_session][2]) if next_session and next_session in b else None
        d2 = ((d2_close / open_px - 1.0) * 100.0) if d2_close and open_px else None
        in_plan_range = None
        if entry_low is not None and entry_high is not None:
            in_plan_range = bool(entry_low <= open_px <= entry_high)
        base.update({
            "entry_open": round(open_px, 3),
            "entry_close": round(close_px, 3),
            "prev_close": round(prev_close, 3) if prev_close else None,
            "gap_pct": round(gap, 2) if gap is not None else None,
            "t1_pct": round(oc, 2),
            "t2_pct": round(d2, 2) if d2 is not None else None,
            "t2_session": next_session,
            "limit_up_open": limit_up_open,
            "gap_too_high": gap_too_high,
            "gap_gt7": gap_gt7,
            "disciplined": disciplined,
            "in_plan_range": in_plan_range,
            "status": "done",
        })
        out_rows.append(base)

    done = [x for x in out_rows if x.get("status") == "done"]
    disciplined = [x for x in done if x.get("disciplined")]
    plan_range = [x for x in disciplined if x.get("in_plan_range")]
    gap_skipped = [x for x in done if not x.get("disciplined")]
    pending = [x for x in out_rows if x.get("status") in {"pending", "pending_data"}]
    entry_days = sorted({x["entry_date"] for x in disciplined if x.get("entry_date")})
    all_entry_days = sorted({x["entry_date"] for x in done if x.get("entry_date")})
    t1 = _stats(disciplined, "t1_pct")
    t2 = _stats(disciplined, "t2_pct")
    t2_net_10w = _stats_net(disciplined, "t2_pct", ROUND_TRIP_COST_10W_PCT)
    t2_net_1w = _stats_net(disciplined, "t2_pct", ROUND_TRIP_COST_1W_PCT)
    t1_all = _stats(done, "t1_pct")
    t2_all = _stats(done, "t2_pct")
    t2_all_net_10w = _stats_net(done, "t2_pct", ROUND_TRIP_COST_10W_PCT)
    t2_all_net_1w = _stats_net(done, "t2_pct", ROUND_TRIP_COST_1W_PCT)
    gap_gt7_rows = [x for x in done if x.get("gap_gt7") or x.get("limit_up_open")]
    t1_plan_range = _stats(plan_range, "t1_pct")

    by_date: list[dict[str, Any]] = []
    for d in sorted(all_entry_days):
        day_rows = [x for x in done if x.get("entry_date") == d]
        day_disc = [x for x in disciplined if x.get("entry_date") == d]
        s = _stats(day_disc, "t1_pct")
        s2 = _stats(day_disc, "t2_pct")
        by_date.append({
            "entry_date": d,
            "n": s["n"],
            "win_rate_pct": s["win_rate_pct"],
            "avg_pct": s["avg_pct"],
            "worst_pct": s["worst_pct"],
            "t2": s2,
            "t2_net_10w": _stats_net(day_disc, "t2_pct", ROUND_TRIP_COST_10W_PCT),
            "t2_net_1w": _stats_net(day_disc, "t2_pct", ROUND_TRIP_COST_1W_PCT),
            "gap_skipped": sum(1 for x in day_rows if not x.get("disciplined")),
            "all_n": len(day_rows),
        })

    enough = bool(t1["n"] >= MIN_REVIEW_SAMPLE and len(entry_days) >= MIN_REVIEW_DAYS)
    t2_avg_txt = f"{t2['avg_pct']:+.2f}%" if t2["avg_pct"] is not None else "—"
    t2_10_txt = f"{t2_net_10w['avg_pct']:+.2f}%" if t2_net_10w["avg_pct"] is not None else "—"
    t2_1_txt = f"{t2_net_1w['avg_pct']:+.2f}%" if t2_net_1w["avg_pct"] is not None else "—"
    t2_note = (
        f"入场日开→收（T+1开→收）仅描述入场日走势，A股T+1下当日买入不能当日卖出；"
        f"最早可实现口径为入场日开→次日收（2日）：毛均值 {t2_avg_txt}（n={t2['n']}）"
        f"；按10万元往返0.30%估算净均值 {t2_10_txt}"
        f"、1万元往返0.60%估算净均值 {t2_1_txt}。"
    )
    if enough:
        verdict = (
            f"已累计 {t1['n']} 笔独立信号、{len(entry_days)} 个入场日；样本仍只覆盖有限市场环境，"
            "只能作为持续核对，不足以证明策略长期有效。" + t2_note
        )
        tone = "accumulating"
    else:
        verdict = (
            f"当前仅 {t1['n']} 笔独立信号、{len(entry_days)} 个可评估入场日"
            f"（待下一交易日 {len(pending)} 笔）。样本远不足以判断选股有效，"
            "请把它当作持续核对，而不是收益证据。" + t2_note
        )
        tone = "insufficient_sample"

    coverage = {
        "signal_rows": len(rows),
        "unique_events": len(out_rows),
        "evaluated_t1": t1["n"],
        "evaluated_t2": t2["n"],
        "pending": len(pending),
        "gap_skipped": len(gap_skipped),
        "gap_gt7_skipped": len(gap_gt7_rows),
        "evaluable_entry_days": len(entry_days),
        "first_signal_at": _signal_info_at(rows[0]),
        "last_signal_at": _signal_info_at(rows[-1]),
        "last_session": sessions[-1],
        "last_evaluated_entry": entry_days[-1] if entry_days else None,
    }
    summary = {
        "t1": t1,
        "t2": t2,
        "t2_net_10w": t2_net_10w,
        "t2_net_1w": t2_net_1w,
        "t1_all": t1_all,
        "t2_all": t2_all,
        "t2_all_net_10w": t2_all_net_10w,
        "t2_all_net_1w": t2_all_net_1w,
        "t1_within_plan_range": t1_plan_range,
        "pending": len(pending),
        "gap_skipped": len(gap_skipped),
        "gap_gt7_skipped": len(gap_gt7_rows),
        "execution_note": "T+1开→收不是A股可实现收益；最早可实现为T+1开→T+2收。净收益仅按近似往返成本估算，不含冲击成本。",
        "tone": tone,
        "sufficient_for_conclusion": enough,
        "verdict": verdict,
    }
    # Newest first for UI readability; all rows are retained for auditability.
    out_rows.sort(key=lambda x: (str(x.get("entry_date") or ""), str(x.get("symbol") or "")), reverse=True)
    result = {
        "available": True,
        "generated_at": now,
        "version": SIGNAL_REVIEW_VERSION,
        "scope": "legacy_mixed" if _legacy_only else ("user" if user_id is not None else "all"),
        "as_of": sessions[-1],
        "method": METHOD_NOTE,
        "gap_limit_pct": GAP_LIMIT_PCT,
        "gap_hard_pct": GAP_HARD_PCT,
        "round_trip_cost_10w_pct": ROUND_TRIP_COST_10W_PCT,
        "round_trip_cost_1w_pct": ROUND_TRIP_COST_1W_PCT,
        "cost_note": COST_NOTE,
        "disclaimer": DISCLAIMER,
        "coverage": coverage,
        "summary": summary,
        "by_entry_date": list(reversed(by_date)),
        "rows": out_rows,
    }
    if not _skip_high_score:
        result["high_score"] = _get_high_score(force_fetch, sessions, now)
    if user_id is not None and not _legacy_only:
        try:
            legacy = build_signal_review(force_fetch=False, user_id=user_id, _legacy_only=True, _skip_high_score=True)
            if legacy.get("available"):
                result["legacy"] = _legacy_block(legacy)
        except Exception:  # noqa: BLE001
            pass
    return result


def maybe_refresh_bars(force: bool = True) -> dict[str, Any]:
    """Background helper: force-refresh the daily bars needed by the review and rebuild it."""

    return build_signal_review(force_fetch=force)


def refresh_forward_cache(*, force: bool = False) -> dict[str, Any]:
    """Daily worker entry: force-refresh bars, rebuild both checks and persist the cache."""

    data = build_signal_review(force_fetch=force)
    _write_forward_cache(data)
    return data
