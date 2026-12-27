"""Daily strategy review: signal-vs-actual execution drift, live-vs-backtest health, and risk-throttle advice.

The review loop closes the gap between "analysis/backtest" and "what actually happened":

1. Every simulated signal is checked against the next session's **actual open/close**:
   open gap, next-day close move, limit-up/down skip, fill price, whether a session
   that should have been replayed is still pending.
2. Each shadow account's live equity is compared with its backtest distribution:
   current drawdown vs backtest max drawdown, rolling 20-day excess vs benchmark,
   consecutive losses, market regime (equal-weight basket above/below MA20/MA60).
3. Triggers produce **defensive actions** (normal / half new-position size / pause new entries)
   which can be applied to the shadow account immediately. Parameter changes are NOT
   auto-optimised on short-term P&L; research-level changes are suggested and must be
   re-validated out-of-sample. This avoids overfitting to a few days of noise.
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np

from . import db, simulation
from .market import iso_now

REVIEW_DISCLAIMER = (
    "复盘只针对QuantDesk虚拟影子盘与历史/实时行情，不连接券商或同花顺，不构成投资建议。"
    "触发阈值是事前设定的风控规则，不是收益预测；参数/规则调整必须重新做样本外检验，禁止根据一两天盈亏频繁调参。"
)

DEFENSE_LABELS = {"normal": "正常执行", "half": "新仓减半", "paused": "暂停新开仓"}
GAP_THRESHOLD_PCT = 3.0
REVERSAL_THRESHOLD_PCT = 2.0


def _market_context(stocks: dict[str, dict[str, Any]], sessions: list[str], latest: str) -> dict[str, Any]:
    """Equal-weight universe index + breadth/regime for the latest completed session."""

    use = [d for d in sessions if d <= latest][-160:]
    by_date: dict[str, list[float]] = {d: [] for d in use}
    for s in stocks.values():
        df = s["df"]
        for d, r in zip(df["date"].astype(str), df["ret1"]):
            if d in by_date and np.isfinite(r):
                by_date[d].append(float(r) / 100.0)
    level = 100000.0
    levels: list[float] = []
    for d in use:
        rs = by_date.get(d) or []
        if rs:
            level *= 1.0 + float(np.mean(rs))
        levels.append(level)
    if not levels:
        return {"regime": "unknown", "label": "数据不足", "risk_note": "无法计算等权基准。"}
    closes = np.array(levels, dtype=float)
    ma20 = float(np.mean(closes[-20:])) if len(closes) >= 20 else float(np.mean(closes))
    ma60 = float(np.mean(closes[-60:])) if len(closes) >= 60 else float(np.mean(closes))
    last = float(closes[-1])
    prev = float(closes[-2]) if len(closes) >= 2 else last
    above20 = above60 = 0
    total = 0
    ret20s = []
    for s in stocks.values():
        df = s["df"]
        m = df["date"].astype(str) == latest
        if not m.any():
            continue
        row = df.loc[m].iloc[-1]
        try:
            ma20 = float(row.get("ma20"))
            ma60 = float(row.get("ma60"))
        except (TypeError, ValueError):
            ma20 = ma60 = float("nan")
        if np.isfinite(ma20) and np.isfinite(ma60):
            total += 1
            above20 += int(float(row["close"]) > ma20)
            above60 += int(float(row["close"]) > ma60)
        try:
            r20 = float(row.get("ret20"))
            if np.isfinite(r20):
                ret20s.append(r20)
        except (TypeError, ValueError):
            pass
    pct20 = round(above20 / total * 100.0, 1) if total else 0.0
    pct60 = round(above60 / total * 100.0, 1) if total else 0.0
    if last > ma20 and ma20 > ma60:
        regime, label = "risk_on", "强势/多头环境"
        note = "等权基准在MA20、MA60上方且MA20>MA60，趋势策略环境相对有利；仍需按个股信号与止损执行。"
    elif last >= ma60:
        regime, label = "weakening", "转弱/震荡环境"
        note = "等权基准跌破MA20但仍在MA60上方：趋势延续性下降，假突破/连续小亏可能增多；建议新仓减半、收紧追高。"
    else:
        regime, label = "risk_off", "弱势/防守环境"
        note = "等权基准跌破MA60：中期趋势转弱，趋势跟踪策略容易连续止损；建议暂停新开仓或仅保留极小试仓，已有持仓严格执行止损/止盈。"
    return {
        "regime": regime, "label": label, "risk_note": note,
        "benchmark_level": round(last, 2), "benchmark_prev": round(prev, 2), "benchmark_day_pct": round((last / prev - 1.0) * 100.0, 2) if prev else 0.0,
        "ma20": round(ma20, 2), "ma60": round(ma60, 2),
        "below_ma20": bool(last < ma20), "below_ma60": bool(last < ma60),
        "above_ma20_pct": pct20, "above_ma60_pct": pct60, "stocks_count": total,
        "median_ret20_pct": round(float(np.median(ret20s)), 2) if ret20s else None,
        "as_of": latest,
    }


def _next_session(sessions: list[str], d: str) -> str | None:
    try:
        i = sessions.index(d)
    except ValueError:
        return None
    return sessions[i + 1] if i + 1 < len(sessions) else None


def _build_account_review(account_id: str, stocks: dict[str, dict[str, Any]], sessions: list[str], latest: str, market: dict[str, Any]) -> dict[str, Any]:
    state = simulation.get_account(account_id)
    a = state["account"]
    strategy = simulation.STRATEGY_BY_ID[a["strategy_id"]]
    defense_mode = str(a.get("params", {}).get("defense_mode") or "normal")
    # Backtest reference metrics (latest stored report).
    backtest: dict[str, Any] = {}
    try:
        with db.read_conn() as conn:
            row = conn.execute("SELECT payload_json FROM strategy_reports WHERE strategy_id=?", (a["strategy_id"],)).fetchone()
        if row:
            rep = json.loads(row["payload_json"])
            for k in ("full", "oos"):
                m = (rep.get(k) or {}).get("metrics") or {}
                backtest[k] = {x: m.get(x) for x in ("total_return_pct", "max_drawdown_pct", "sharpe", "win_rate_pct", "trades_closed", "avg_holding_days")}
    except Exception:
        backtest = {}
    with db.read_conn() as conn:
        signals = [dict(r) for r in conn.execute("SELECT * FROM sim_signals WHERE account_id=? ORDER BY signal_date DESC,id DESC LIMIT 60", (account_id,)).fetchall()]
        orders = [dict(r) for r in conn.execute("SELECT * FROM sim_pending_orders WHERE account_id=? ORDER BY id", (account_id,)).fetchall()]
        trades = [dict(r) for r in conn.execute("SELECT * FROM sim_trades WHERE account_id=? ORDER BY trade_date,id", (account_id,)).fetchall()]
        eq_rows = [dict(r) for r in conn.execute("SELECT * FROM sim_equity WHERE account_id=? ORDER BY date", (account_id,)).fetchall()]
    order_by_signal: dict[tuple[str, str, str], dict[str, Any]] = {}
    for o in orders:
        order_by_signal[(o["signal_date"], o["symbol"], o["side"])] = o
    rows: list[dict[str, Any]] = []
    flags: list[dict[str, Any]] = []
    filled = skipped = stale_pending = awaiting = signal_only = 0
    gap_events: list[dict[str, Any]] = []
    reversal_events: list[dict[str, Any]] = []
    limit_skips: list[dict[str, Any]] = []
    for sig in signals:
        sym = sig["symbol"]
        nd = _next_session(sessions, sig["signal_date"])
        order = order_by_signal.get((sig["signal_date"], sym, sig["action"]))
        item: dict[str, Any] = {
            "signal_date": sig["signal_date"], "code": sig["code"], "name": sig["name"], "symbol": sym, "action": sig["action"],
            "signal_price": round(float(sig.get("price") or 0), 3), "reason": sig.get("reason", ""),
            "next_date": nd, "next_open": None, "next_close": None, "open_gap_pct": None, "next_close_move_pct": None,
            "favorable_move_pct": None, "status": "awaiting_next_session", "status_label": "待下一交易日验证",
            "fill_price": None, "fill_date": None, "order_status": order.get("status") if order else None,
            "order_note": order.get("note", "") if order else "", "flags": [],
        }
        if nd is None or nd > latest:
            awaiting += 1
            rows.append(item)
            continue
        bar = simulation._bar(stocks, sym, nd)
        if bar is None:
            awaiting += 1
            item["status_label"] = "等待行情"
            rows.append(item)
            continue
        nopen, nclose = float(bar["open"]), float(bar["close"])
        sig_px = float(sig.get("price") or 0)
        gap = (nopen / sig_px - 1.0) * 100.0 if sig_px else None
        close_move = (nclose / sig_px - 1.0) * 100.0 if sig_px else None
        favorable = close_move if sig["action"] == "buy" else (-close_move if close_move is not None else None)
        item.update({"next_open": round(nopen, 3), "next_close": round(nclose, 3), "open_gap_pct": round(gap, 2) if gap is not None else None,
                     "next_close_move_pct": round(close_move, 2) if close_move is not None else None, "favorable_move_pct": round(favorable, 2) if favorable is not None else None})
        if not order:
            signal_only += 1
            item["status"] = "signal_only"; item["status_label"] = "仅信号(无委托)"
        elif order["status"] == "filled":
            filled += 1
            item["status"] = "filled"; item["status_label"] = "已按模拟成交"
            item["fill_price"] = order.get("fill_price"); item["fill_date"] = order.get("fill_date")
        elif order["status"] == "skipped":
            skipped += 1
            item["status"] = "skipped"; item["status_label"] = "被跳过/未成交"
        else:
            stale_pending += 1
            item["status"] = "stale_pending"; item["status_label"] = "应回放但仍待处理"
        # actual execution/open mismatch flags
        if order and order["status"] == "skipped" and ("涨跌停" in str(order.get("note", "")) or "涨停" in str(order.get("note", "")) or "跌停" in str(order.get("note", ""))):
            item["flags"].append("limit_skip")
            limit_skips.append(item)
            flags.append({"type": "limit_skip", "level": "info", "code": item["code"], "name": item["name"], "detail": f"{item['signal_date']}信号→{nd}开盘：{order.get('note', '涨跌停未成交')}"})
        if gap is not None and abs(gap) >= GAP_THRESHOLD_PCT:
            item["flags"].append("open_gap")
            gap_events.append(item)
            flags.append({"type": "open_gap", "level": "watch", "code": item["code"], "name": item["name"],
                          "detail": f"{item['signal_date']}信号价{sig_px:.2f}→{nd}开盘{nopen:.2f}，跳空{gap:+.2f}%（{'高开追买' if gap > 0 else '低开卖出'}偏差）"})
        if close_move is not None:
            adverse = (sig["action"] == "buy" and close_move <= -REVERSAL_THRESHOLD_PCT) or (sig["action"] == "sell" and close_move >= REVERSAL_THRESHOLD_PCT)
            if adverse:
                item["flags"].append("close_reversal")
                reversal_events.append(item)
                flags.append({"type": "close_reversal", "level": "watch", "code": item["code"], "name": item["name"],
                              "detail": f"{item['signal_date']}{'买入' if sig['action'] == 'buy' else '卖出'}信号价{sig_px:.2f}→{nd}收盘{nclose:.2f}，次日收盘反向{close_move:+.2f}%"})
        rows.append(item)
    rows = rows[:24]
    # -------- live equity vs backtest / benchmark --------
    eq = [float(r["equity"]) for r in eq_rows]
    bench = [float(r.get("benchmark") or 100000.0) for r in eq_rows]
    n = len(eq)
    cur_dd = 0.0
    max_dd = 0.0
    if n >= 2:
        peak = np.maximum.accumulate(np.array(eq))
        dd = eq / peak - 1.0
        cur_dd = float(dd[-1] * 100.0)
        max_dd = float(np.min(dd) * 100.0)
    rolling_excess = None
    rolling_days = 0
    if n >= 3:
        k = min(20, n - 1)
        sr = (eq[-1] / eq[-1 - k] - 1.0) * 100.0
        br = (bench[-1] / bench[-1 - k] - 1.0) * 100.0 if bench[-1 - k] else 0.0
        rolling_excess = round(sr - br, 2)
        rolling_days = k
    closed = [t for t in trades if t["side"] == "sell" and t.get("pnl") is not None]
    consecutive_losses = 0
    for t in reversed(closed):
        if float(t.get("pnl") or 0) < 0:
            consecutive_losses += 1
        else:
            break
    recent_closed = closed[-10:]
    recent_win_rate = round(sum(1 for t in recent_closed if float(t.get("pnl") or 0) > 0) / len(recent_closed) * 100.0, 1) if recent_closed else None
    backtest_mdd = abs(float((backtest.get("full") or {}).get("max_drawdown_pct") or 0.0))
    backtest_win = (backtest.get("full") or {}).get("win_rate_pct")
    backtest_ret = (backtest.get("full") or {}).get("total_return_pct")
    health_score = 100
    triggers: list[dict[str, Any]] = []
    recommendations: list[str] = []
    research_notes: list[str] = []

    def trig(code: str, level: str, title: str, detail: str, action: str) -> None:
        triggers.append({"code": code, "level": level, "title": title, "detail": detail, "action": action})

    # Market regime trigger (applies to all active accounts, independent of equity length)
    if market.get("regime") == "risk_off":
        trig("market_risk_off", "watch", "市场环境转弱（防守）", f"等权基准{market['benchmark_level']:.0f}<MA60 {market['ma60']:.0f}；仅{market['above_ma20_pct']:.0f}%个股站上MA20、{market['above_ma60_pct']:.0f}%站上MA60。", "趋势策略易连续假突破：建议新仓减半或暂停新开仓；已有仓位严格按收盘跌破MA20/止损离场；等基准重新站上MA20再评估恢复。")
        research_notes.append("研究层候选：为G/H加入“等权基准>MA20且市场宽度>40%才允许新开仓”的市场开关；需作为新版本重新做训练/样本外回测，不可直接根据近期行情改参数。")
    elif market.get("regime") == "weakening":
        trig("market_weakening", "watch", "市场转弱/震荡（提醒）", f"等权基准{market['benchmark_level']:.0f}跌破MA20 {market['ma20']:.0f}，仍在MA60 {market['ma60']:.0f}上方；站上MA20个股仅{market['above_ma20_pct']:.0f}%。", "趋势延续性下降：新开仓减半、避免追高；已有持仓按规则持有/止损，不因单日波动改参数。")
        research_notes.append("研究层候选：观察未来20日基准是否收复MA20；若连续弱势，复盘“开盘高开不追/市场过滤”是否降低假突破。")
    if stale_pending > 0:
        trig("stale_pending", "alert", "存在应回放但仍在等待的信号", f"{stale_pending}笔信号的下一交易日已收盘，但模拟挂单仍未处理（可能尚未运行回放）。", "立即点“回放并生成复盘”/“运行模拟盘”，按实际次日开盘补记成交，再判断偏差；不要用未成交数据评估策略。")
    if gap_events:
        worst = max(abs(float(x["open_gap_pct"] or 0)) for x in gap_events)
        trig("open_gap", "watch", "信号价与次日实际开盘明显不匹配", f"{len(gap_events)}笔信号次日开盘跳空≥{GAP_THRESHOLD_PCT:.0f}%（最大{worst:.2f}%）；高开会抬高买入成本、低开会压低卖出价。", "复盘时按实际开盘/成交价重算盈亏，不用信号日收盘价自欺；高开>2%可考虑放弃追买或改用限价；观察是否集中在特定消息/弱势日。")
        if len(gap_events) >= 2:
            research_notes.append("研究层候选：在回测中加入“次日开盘涨幅>2%则不买/跌停/低开卖出”的执行过滤，并重新做样本外检验；不要直接调指标阈值。")
    if reversal_events:
        trig("close_reversal", "watch", "信号次日收盘反向", f"{len(reversal_events)}笔信号在次日收盘相对信号价反向≥{REVERSAL_THRESHOLD_PCT:.0f}%，说明日线信号存在隔夜/次日反转。", "将这批示号单独标记，记录当日大盘/消息；若集中出现，降低仓位/暂停加仓，等连续2个20日窗口仍弱再改规则。")
    if limit_skips:
        trig("limit_skip", "info", "涨跌停导致模拟未成交", f"{len(limit_skips)}笔信号因开盘涨停/跌停被跳过；回测按无法成交处理。", "对照同花顺模拟赛是否排队成交；若实际可成交而影子盘未成交，记录成交率差异，不要简单用信号价假设成交。")
    if n >= 2:
        dd_ref = max(20.0, backtest_mdd)
        if max_dd <= -dd_ref or cur_dd <= -max(35.0, dd_ref):
            trig("drawdown_alert", "alert", "回撤触及/超过历史回测上限", f"当前回撤{cur_dd:.2f}%，最大回撤{max_dd:.2f}%；回测全期最大回撤{backtest_mdd:.2f}%。", "进入防守：暂停新开仓（已有持仓按规则止损/止盈），禁止加仓摊平；若回撤持续扩大，暂停该策略并重新做样本外验证，而不是马上改参数追近期行情。")
        elif max_dd <= -0.75 * dd_ref or cur_dd <= -0.75 * dd_ref:
            trig("drawdown_watch", "watch", "回撤接近回测上限的75%", f"当前回撤{cur_dd:.2f}%，最大回撤{max_dd:.2f}%；回测全期最大回撤{backtest_mdd:.2f}%。", "新开仓减半、严格止损；准备防守预案，不因短期回撤直接调参。")
    if rolling_excess is not None and rolling_days >= 10:
        if rolling_excess <= -10.0:
            trig("rolling_underperform_alert", "alert", f"近{rolling_days}个交易日显著跑输基准", f"策略滚动超额{rolling_excess:+.2f}pp（基准为同116只等权）。", "暂停新开仓/减半，检查是否市场风格切换到震荡或策略近期信号质量下降；至少观察连续2个20日窗口，必要时用新的样本外数据重检，不在亏损日临时改参数。")
        elif rolling_excess <= -5.0:
            trig("rolling_underperform_watch", "watch", f"近{rolling_days}个交易日跑输基准", f"策略滚动超额{rolling_excess:+.2f}pp。", "新开仓减半，保持原规则执行；继续记录每日实际成交与滑点，等待更长样本。")
    if consecutive_losses >= 4:
        trig("loss_streak", "watch", f"连续亏损{consecutive_losses}笔", f"最近{consecutive_losses}笔平仓全部亏损；趋势策略胜率约30%~40%，连亏属于正常回撤区间，但需防止情绪化操作。", "保持单笔风险≤成本跌8%/按规则离场，禁止加仓摊平或放大仓位；若同时触发回撤/跑输预警则执行防守模式。")
    if closed and recent_win_rate is not None and backtest_win is not None and len(closed) >= 10:
        if recent_win_rate < float(backtest_win) - 25.0:
            trig("winrate_drift", "watch", "近期胜率明显低于回测", f"最近{len(recent_closed)}笔胜率{recent_win_rate:.1f}%，回测全期胜率{float(backtest_win):.1f}%。", "样本仍小，先观察；检查是否执行偏差（跳空/未成交/提前卖出）而非策略失效，避免仅凭几笔连亏改参数。")
    if awaiting > 0:
        trig("awaiting_execution", "info", f"{awaiting}条信号待下一交易日验证", "尚未到下一交易日开盘/收盘，无法判断实际成交与信号偏差。", "下一交易日15:05后运行“回放并生成复盘”：系统会按实际开盘/收盘计算跳空、滑点、未成交与次日反向；先验证再决定是否调整。")
    if defense_mode == "paused" and any(o.get("side") == "buy" for o in state.get("pending_orders", [])):
        trig("defense_paused_pending", "info", "暂停新开仓已生效", f"有{sum(1 for o in state.get('pending_orders', []) if o.get('side') == 'buy')}条待买信号将在开盘被跳过（防守模式=暂停新开仓）；卖出信号仍正常执行。", "若接下来市场环境恢复或复盘认为风险解除，可在下方将防守模式恢复为正常/减半。")
    if defense_mode in ("half", "paused") and not any(t["code"].startswith("defense_") for t in triggers):
        trig("defense_active", "info", f"当前防守模式：{DEFENSE_LABELS.get(defense_mode, defense_mode)}", "这是你/复盘主动设置的风控节流，不是策略信号本身改变。", "该模式下新开仓按减半或暂停执行，已有持仓的止损/止盈不变；市场/回撤恢复后可切回正常。")

    # Suggested defense mode: pause on alert, half on watch, normal otherwise.
    levels = {t["level"] for t in triggers}
    if "alert" in levels:
        suggested_mode = "paused"; reason = "出现红色预警：建议暂停新开仓（已有持仓按规则止损/止盈），避免在策略逆风期继续加仓。"
    elif "watch" in levels:
        suggested_mode = "half"; reason = "出现黄色提醒：建议新开仓减半、继续按原规则执行；若升级为红色预警则暂停新开仓。"
    else:
        suggested_mode = "normal"; reason = "暂无风控触发：按原规则与仓位执行，继续收集前瞻样本。"
    for t in triggers:
        health_score -= {"alert": 25, "watch": 10, "info": 2}.get(t["level"], 0)
    health_score = max(0, min(100, int(health_score)))
    if "alert" in levels:
        status = "alert"
    elif "watch" in levels:
        status = "watch"
    elif n < 10 and not closed:
        status = "warming"
    else:
        status = "normal"
    status_label = {"alert": "红色预警 · 需要防守", "watch": "黄色提醒 · 加强监控", "warming": "观察期 · 样本积累中", "normal": "正常 · 按规则执行"}[status]
    if n < 10:
        recommendations.append(f"当前仅{n}个净值点（{'空仓待成交' if n <= 2 else '净值样本不足10日'}）：统计上还不能判断策略是否失效；至少积累30笔平仓或1–3个月（并经历一次回撤/震荡）再做参数级调整。")
    elif status == "normal":
        recommendations.append("当前未触发复盘风控阈值：按G/H原规则和仓位执行，每个交易日收盘后复盘实际开盘/收盘偏差，不因单日盈亏改参数。")
    for t in triggers:
        if t["action"] and t["action"] not in recommendations:
            recommendations.append(f"[{t['title']}] {t['action']}")
    recommendations.append("调整纪律：优先用“防守模式（新仓减半/暂停）”控制风险；指标/参数改动必须记录假设→在训练/样本外重新回测→前瞻小仓验证，禁止根据1~3天盈亏直接改阈值。")
    return {
        "account_id": account_id, "name": a["name"], "strategy_id": a["strategy_id"], "strategy_name": a["strategy_name"],
        "trade_date": latest, "generated_at": iso_now(), "status": status, "status_label": status_label, "health_score": health_score,
        "defense_mode": defense_mode, "defense_label": DEFENSE_LABELS.get(defense_mode, defense_mode),
        "suggested_defense": {"mode": suggested_mode, "label": DEFENSE_LABELS.get(suggested_mode, suggested_mode), "reason": reason},
        "summary": {
            "total_equity": a["total_equity"], "total_return_pct": a["total_return_pct"], "benchmark_return_pct": a["benchmark_return_pct"], "excess_return_pct": a["excess_return_pct"],
            "current_drawdown_pct": round(cur_dd, 2), "max_drawdown_pct": round(max_dd, 2), "backtest_maxdd_pct": round(backtest_mdd, 2),
            "rolling_excess_pct": rolling_excess, "rolling_days": rolling_days,
            "recent_closed": len(recent_closed), "recent_win_rate_pct": recent_win_rate, "consecutive_losses": consecutive_losses,
            "open_positions": len(state["positions"]), "pending_orders": len(state["pending_orders"]), "equity_points": n,
            "backtest_full_return_pct": backtest_ret, "backtest_win_rate_pct": backtest_win,
        },
        "backtest": backtest,
        "execution": {
            "signals_reviewed": len(signals), "awaiting": awaiting, "filled": filled, "skipped": skipped, "stale_pending": stale_pending, "signal_only": signal_only,
            "gap_events": len(gap_events), "reversal_events": len(reversal_events), "limit_skips": len(limit_skips),
            "gap_threshold_pct": GAP_THRESHOLD_PCT, "reversal_threshold_pct": REVERSAL_THRESHOLD_PCT,
            "rows": rows,
        },
        "triggers": triggers, "recommendations": recommendations, "research_notes": research_notes,
    }


def run_review(account_id: str | None = None, *, replay: bool = True) -> dict[str, Any]:
    """Replay active simulation accounts (optional) then compute + persist review snapshots."""

    now = iso_now()
    with db.read_conn() as conn:
        ids = [r["id"] for r in conn.execute("SELECT id FROM sim_accounts WHERE status='active' ORDER BY created_at").fetchall()]
    if account_id:
        if account_id not in ids:
            # also accept stopped account explicitly
            with db.read_conn() as conn:
                row = conn.execute("SELECT id FROM sim_accounts WHERE id=?", (account_id,)).fetchone()
            if not row:
                raise KeyError(f"模拟账户不存在: {account_id}")
        ids = [account_id]
    replay_errors: list[str] = []
    if replay:
        for i in ids:
            try:
                simulation.run_account(i)
            except Exception as exc:  # noqa: BLE001
                replay_errors.append(f"{i}: {type(exc).__name__}: {exc}")
    stocks, latest = simulation._features_for_simulation()
    sessions = simulation._sessions(stocks)
    market = _market_context(stocks, sessions, latest)
    accounts: list[dict[str, Any]] = []
    for i in ids:
        try:
            rv = _build_account_review(i, stocks, sessions, latest, market)
        except Exception as exc:  # noqa: BLE001
            replay_errors.append(f"review {i}: {type(exc).__name__}: {exc}")
            continue
        rv["market"] = market
        rv["generated_at"] = now
        with db.write_conn() as conn:
            conn.execute(
                "INSERT INTO review_snapshots(account_id,strategy_id,trade_date,generated_at,status,health_score,payload_json) VALUES (?,?,?,?,?,?,?) ON CONFLICT(account_id,trade_date) DO UPDATE SET generated_at=excluded.generated_at,status=excluded.status,health_score=excluded.health_score,payload_json=excluded.payload_json",
                (i, rv["strategy_id"], latest, now, rv["status"], rv["health_score"], json.dumps(rv, ensure_ascii=False)),
            )
        accounts.append(rv)
    return {"generated_at": now, "trade_date": latest, "market": market, "accounts": accounts, "disclaimer": REVIEW_DISCLAIMER, "replay_errors": replay_errors, "replayed": bool(replay)}


def latest_review() -> dict[str, Any]:
    """Return the latest persisted snapshot per active account; if absent, compute without replaying."""

    with db.read_conn() as conn:
        active = [r["id"] for r in conn.execute("SELECT id FROM sim_accounts WHERE status='active' ORDER BY created_at").fetchall()]
        rows = conn.execute("SELECT * FROM review_snapshots ORDER BY trade_date DESC,id DESC").fetchall()
    seen: set[str] = set()
    accounts: list[dict[str, Any]] = []
    generated_at = None
    trade_date = None
    market: dict[str, Any] = {}
    for r in rows:
        if r["account_id"] in seen or (active and r["account_id"] not in active):
            continue
        seen.add(r["account_id"])
        try:
            p = json.loads(r["payload_json"])
        except Exception:
            continue
        accounts.append(p)
        generated_at = generated_at or p.get("generated_at") or r["generated_at"]
        trade_date = trade_date or p.get("trade_date") or r["trade_date"]
        market = market or p.get("market") or {}
    if not accounts:
        return run_review(None, replay=False)
    return {"generated_at": generated_at, "trade_date": trade_date, "market": market, "accounts": accounts, "disclaimer": REVIEW_DISCLAIMER, "replay_errors": [], "replayed": False}
