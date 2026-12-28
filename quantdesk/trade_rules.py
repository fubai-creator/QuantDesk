"""Rule-based trade planning (V3.8).

Connects the selection side to the rule strategies from the strategy lab:
    stock → rule strategy → copyable 同花顺 AI prompt + precise QuantDesk rule + risk levels
    + broker setup checklist → saved per-user plan (status tracking).

We do NOT place orders or log into 同花顺/券商. 同花顺 has no public personal auto-trading API;
the user copies the natural-language prompt into 同花顺 AI策略编辑助手 (or sets the price risk
levels as broker conditional orders). The prompt always includes the stock name + code, buy
condition and sell condition, because 同花顺's assistant rejects text that lacks them.
"""
from __future__ import annotations

import json
import uuid
from typing import Any

from . import db as db_module
from . import strategy_lab
from .market import iso_now

PLAN_STATUSES = ("planned", "armed", "triggered", "canceled", "expired")
PLAN_STATUS_LABELS = {
    "planned": "待设置",
    "armed": "已在券商或同花顺设置",
    "triggered": "已触发或已成交",
    "canceled": "已取消",
    "expired": "已过期",
}


def _f(v: Any) -> float | None:
    try:
        if v is None:
            return None
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def _clause(text: Any) -> str:
    s = " ".join(str(text or "").split()).strip()
    return s.rstrip("。；;，,")


def _find_stock(payload: dict[str, Any], raw_symbol: str) -> dict[str, Any] | None:
    raw = str(raw_symbol or "").strip().lower()
    if not raw:
        return None
    digits = "".join(ch for ch in raw if ch.isdigit())
    candidates = []
    for key in ("advanced", "universe", "fund_advanced"):
        candidates.extend(payload.get(key) or [])
    for x in candidates:
        sym = str(x.get("symbol") or "").lower()
        code = str(x.get("code") or "")
        if raw == sym or (digits and digits == code) or (len(raw) >= 6 and raw[-6:] == code):
            return x
    return None


def _backtest_payload(strategy_id: str) -> dict[str, Any] | None:
    try:
        with db_module.read_conn() as conn:
            row = conn.execute("SELECT payload_json, updated_at FROM strategy_reports WHERE strategy_id=?", (strategy_id,)).fetchone()
    except Exception:  # noqa: BLE001
        return None
    if not row:
        return None
    try:
        data = json.loads(row["payload_json"])
    except (TypeError, ValueError):
        return None
    keys = ["total_return_pct", "max_drawdown_pct", "win_rate_pct", "trades_closed", "avg_holding_days", "sharpe", "profit_factor", "benchmark_return_pct", "excess_return_pct", "annualized_pct"]
    out: dict[str, Any] = {"updated_at": row["updated_at"]}
    for w in ("full", "train", "oos"):
        metrics = ((data.get(w) or {}).get("metrics") or {})
        out[w] = {k: metrics.get(k) for k in keys}
    bwin = data.get("backtest_window")
    if isinstance(bwin, (list, tuple)) and len(bwin) == 2:
        base_note = str(data.get("window_note") or f"研究窗口 {bwin[0]}~{bwin[1]}；train=7–9月校准段；oos=10–12月验证段。")
    else:
        base_note = (
            f"全期 {strategy_lab.FULL_START}~{strategy_lab.OOS_END}｜训练 {strategy_lab.TRAIN_START}~{strategy_lab.TRAIN_END}｜样本外 {strategy_lab.OOS_START}~{strategy_lab.OOS_END}；"
        )
    out["backtest_window"] = bwin if isinstance(bwin, (list, tuple)) and len(bwin) == 2 else None
    out["window_note"] = (
        base_note
        + "116只流动性池，T日收盘信号→T+1开盘成交，含佣金/印花税/滑点，涨跌停开盘不成交；历史回测不等于未来收益。"
    )
    return out


def _position_hint(item: dict[str, Any], settings: dict[str, Any]) -> str:
    plan = item.get("plan") or {}
    if plan.get("shares"):
        return f"参考仓位：约 {plan.get('shares')} 股（约 ¥{plan.get('estimated_amount', 0):,.0f}，最大亏损约 ¥{plan.get('max_loss', 0):,.0f}）；以你的账户与风险预算为准。"
    try:
        cap = float(settings.get("capital") or 0)
        pct = float(settings.get("max_position_pct") or 0)
        return f"参考单票上限：本金 ¥{cap:,.0f} × {pct:.0f}% ≈ ¥{cap * pct / 100:,.0f}；短线策略建议更小仓位分批，单笔风险不超过账户的 1%–2%。"
    except (TypeError, ValueError):
        return "短线/规则策略建议小仓分批，单笔风险不超过账户 1%–2%。"


def generate_plan(
    payload: dict[str, Any],
    symbol: str,
    strategy_id: str,
    *,
    shares: int | None = None,
    note: str = "",
    saved_plan_id: str | None = None,
) -> dict[str, Any]:
    """Build a rule-trade plan for one stock and one strategy. Pure computation."""

    stock = _find_stock(payload, symbol)
    if not stock:
        raise ValueError("未找到该股票，请先刷新全市场或核对代码。")
    if stock.get("asset_class") == "fund":
        raise ValueError("规则策略目前只支持 A 股个股；场内基金请使用到价条件单。")
    strategy = strategy_lab.STRATEGY_BY_ID.get(str(strategy_id or ""))
    if not strategy:
        raise ValueError("未知策略，请刷新策略库后重试。")
    settings = payload.get("settings") or {}
    name = str(stock.get("name") or "")
    code = str(stock.get("code") or "")
    price = _f(stock.get("price")) or 0.0
    ths_buy = _clause(strategy.get("ths_buy") or strategy.get("buy_cn") or "出现买入信号")
    ths_sell = _clause(strategy.get("ths_sell") or strategy.get("sell_cn") or "出现卖出信号")
    def _pct(v: Any) -> float | None:
        x = _f(v)
        if x is None:
            return None
        # Strategy lab stores 0.08 for 8%; present it as percent in prompts/plans.
        return x * 100.0 if abs(x) <= 1.0 else x

    stop_loss_pct = _pct(strategy.get("stop_loss_pct"))
    trail_stop_pct = _pct(strategy.get("trail_stop_pct"))
    max_hold_days = strategy.get("max_hold_days")
    max_entry_gap_pct = _f(strategy.get("max_entry_gap_pct"))
    stop_price = round(price * (1.0 - stop_loss_pct / 100.0), 2) if price and stop_loss_pct else None
    risk_sell_parts = []
    if stop_loss_pct:
        risk_sell_parts.append(f"收盘价跌破买入成本 {stop_loss_pct:g}% 时止损卖出")
    if trail_stop_pct:
        risk_sell_parts.append(f"自持仓期最高收盘价回撤 {trail_stop_pct:g}% 时移动止盈卖出")
    if max_hold_days:
        risk_sell_parts.append(f"最长持有 {int(max_hold_days)} 个交易日，到期次日开盘卖出")
    prompt = f"{name}（{code}）：{ths_buy}时买入，{ths_sell}时卖出"
    if risk_sell_parts:
        prompt += "；风控：" + "，".join(risk_sell_parts)
    prompt += "。"
    simple_buy = _clause(strategy.get("ths_buy_simple") or ths_buy)
    simple_sell = _clause(strategy.get("ths_sell_simple") or ths_sell)
    prompt_simple = f"{name}（{code}）：{simple_buy}时买入，{simple_sell}时卖出。"
    if risk_sell_parts:
        prompt_simple += " 风控：" + "，".join(risk_sell_parts) + "。"

    entry_filter = ""
    if max_entry_gap_pct is not None:
        entry_filter = f"次日开盘高开超过 {max_entry_gap_pct:g}% 不追（放弃本次信号）；开盘涨停无法买入则放弃。"
    elif strategy.get("flow_required"):
        entry_filter = "仅在历史资金流数据可用时参考；开盘涨停无法买入。"
    else:
        entry_filter = "次日开盘涨停无法买入则放弃；若大幅高开（>5%）不建议追高。"

    qrule = {
        "buy": str(strategy.get("definition") or strategy.get("display_rule") or ths_buy),
        "sell": str(strategy.get("sell_cn") or ths_sell),
        "stop_loss": f"收盘跌破成本 {stop_loss_pct:g}% 止损（参考价 ¥{stop_price:.2f}）" if stop_loss_pct and stop_price else "无固定止损（以策略卖出信号为准）",
        "take_profit": f"自持仓最高收盘回撤 {trail_stop_pct:g}% 移动止盈" if trail_stop_pct else "按策略卖出信号离场",
        "max_hold": f"最长持有 {int(max_hold_days)} 个交易日" if max_hold_days else "无固定持有期，按卖出信号",
        "entry_filter": entry_filter,
        "position_hint": _position_hint(stock, settings),
    }
    checklist = [
        {
            "title": "同花顺 AI 策略编辑助手",
            "steps": [
                "复制下面的「同花顺口令」（已包含股票名称/代码、买入条件、卖出条件；这是同花顺能识别的必要三要素）。",
                "同花顺App → 个股/问财策略 → AI策略编辑助手 → 粘贴口令并发送。",
                "核对识别出的股票名称、买入条件、卖出条件是否一致；查看“回测效果”后再决定是否“添加到我的”。",
                "若复杂条件识别失败：改用「简化版口令」，或把指标条件拆成两句分别输入；同花顺不同版本口径可能不同，以App实际识别与回测为准。",
            ],
            "copy": prompt,
            "copy_label": "复制同花顺口令（含股票名+买入+卖出）",
        },
        {
            "title": "到价风控（券商条件单 / 同花顺价格预警）",
            "lines": [
                (f"止损参考价 ¥{stop_price:.2f}（现价 ¥{price:.2f} × (1 − {stop_loss_pct:g}%)）；可在券商条件单/同花顺预警设置“价格≤止损价卖出/提醒”。" if stop_price and stop_loss_pct else "该策略无固定价格止损；可按你的纪律在券商条件单/预警设置价格保护。"),
                (f"移动止盈：自持仓最高收盘回撤 {trail_stop_pct:g}%；若券商只能设固定价，需每日收盘后手工上移止损价或改用同花顺策略/预警。" if trail_stop_pct else "按策略卖出信号执行；可按个人纪律设置价格预警。"),
                "多数券商条件单只支持价格触发，无法表达均线/量价/资金流等指标规则；指标规则请在同花顺AI策略/预警中设置，或人工盯盘。",
            ],
        },
        {
            "title": "执行纪律",
            "lines": [
                entry_filter,
                qrule["max_hold"] + "；不要因为短线波动临时改规则。",
                qrule["position_hint"],
                "先用模拟/小仓验证 1–3 个月、30 笔以上，再评估是否加大资金；单日/单周盈亏不能证明策略有效。",
            ],
        },
    ]
    warnings = [
        "同花顺/券商没有面向个人的官方自动交易API；QuantDesk 不会登录你的同花顺/券商账号，也不会代下单。自动交易需你在同花顺或券商App内设置并自行确认权限与风险。",
        "规则计划只是按历史数据与当前快照生成的执行草案，不构成投资建议；历史回测/统计不代表未来收益。",
        "若使用同花顺 AI 策略编辑助手：必须包含「股票名称＋买入条件＋卖出条件」，否则会提示缺少描述而生成失败（你截图里的失败就是这个原因）。",
    ]
    if str(strategy.get("group")) == "short_term":
        warnings.append("短线策略为高风险研究：持有1–3日、可能连续大幅波动；我们的首板样本显示追涨停次日开盘买入的期望为负，务必小仓+止损。")
    if strategy.get("flow_required"):
        warnings.append("该策略依赖历史资金流数据，样本仅约最近120个交易日、且部分个股缺失；训练期/长期有效性有限。")

    return {
        "ok": True,
        "generated_at": iso_now(),
        "saved_plan_id": saved_plan_id,
        "symbol": str(stock.get("symbol") or ""),
        "code": code,
        "name": name,
        "price": price,
        "change_pct": stock.get("change_pct"),
        "board": stock.get("board"),
        "asset_class": stock.get("asset_class") or "stock",
        "strategy": {
            "id": strategy.get("id"),
            "name": strategy.get("name"),
            "group": strategy.get("group"),
            "buy_cn": strategy.get("buy_cn"),
            "sell_cn": strategy.get("sell_cn"),
            "ths_buy": strategy.get("ths_buy") or strategy.get("buy_cn"),
            "ths_sell": strategy.get("ths_sell") or strategy.get("sell_cn"),
            "definition": strategy.get("definition"),
            "thesis": strategy.get("thesis"),
            "stop_loss_pct": stop_loss_pct,
            "trail_stop_pct": trail_stop_pct,
            "max_hold_days": max_hold_days,
            "max_entry_gap_pct": max_entry_gap_pct,
            "flow_required": bool(strategy.get("flow_required")),
        },
        "ths": {
            "prompt": prompt,
            "prompt_simple": prompt_simple,
            "note": "同花顺 AI 策略编辑助手要求包含股票名称、买入条件、卖出条件；已包含股票名与代码。若仍生成失败，请用简化版并核对指标名称。",
        },
        "quant_rule": qrule,
        "risk": {
            "stop_loss_pct": stop_loss_pct,
            "stop_price": stop_price,
            "trail_stop_pct": trail_stop_pct,
            "max_hold_days": max_hold_days,
            "max_entry_gap_pct": max_entry_gap_pct,
            "shares": int(shares) if shares else (stock.get("plan") or {}).get("shares"),
        },
        "backtest": _backtest_payload(str(strategy.get("id"))),
        "broker_checklist": checklist,
        "warnings": warnings,
        "note": str(note or "")[:300],
    }


# ---------------------------------------------------------------------------
# Saved plans (per-user)
# ---------------------------------------------------------------------------
def _saved_row(row: Any) -> dict[str, Any]:
    d = dict(row)
    try:
        plan = json.loads(d.get("plan_json") or "{}")
    except (TypeError, ValueError):
        plan = {}
    return {
        "id": d.get("id"),
        "status": d.get("status"),
        "status_label": PLAN_STATUS_LABELS.get(d.get("status"), d.get("status")),
        "note": d.get("note") or "",
        "created_at": d.get("created_at"),
        "updated_at": d.get("updated_at"),
        "symbol": d.get("symbol"),
        "code": d.get("code"),
        "name": d.get("name"),
        "strategy_id": d.get("strategy_id"),
        "strategy_name": d.get("strategy_name"),
        "plan": {**(plan or {}), "saved_plan_id": d.get("id")},
    }


def list_plans(user_id: str, limit: int = 50) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit or 50), 200))
    with db_module.read_conn() as conn:
        rows = conn.execute("SELECT * FROM rule_trade_plans WHERE user_id=? ORDER BY created_at DESC, rowid DESC LIMIT ?", (user_id, limit)).fetchall()
    return [_saved_row(r) for r in rows]


def get_plan(user_id: str, plan_id: str) -> dict[str, Any] | None:
    with db_module.read_conn() as conn:
        row = conn.execute("SELECT * FROM rule_trade_plans WHERE id=? AND user_id=?", (plan_id, user_id)).fetchone()
    return _saved_row(row) if row else None


def create_plan(user_id: str, payload: dict[str, Any], symbol: str, strategy_id: str, *, shares: int | None = None, note: str = "") -> dict[str, Any]:
    plan = generate_plan(payload, symbol, strategy_id, shares=shares, note=note)
    pid = "rtp_" + uuid.uuid4().hex[:14]
    now = iso_now()
    plan["saved_plan_id"] = pid
    with db_module.write_conn() as conn:
        conn.execute(
            "INSERT INTO rule_trade_plans(id,user_id,symbol,code,name,strategy_id,strategy_name,plan_json,status,note,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, user_id, plan["symbol"], plan["code"], plan["name"], plan["strategy"]["id"], plan["strategy"]["name"], json.dumps({k: v for k, v in plan.items() if k != "saved_plan_id"}, ensure_ascii=False), "planned", str(note or "")[:300], now, now),
        )
    saved = get_plan(user_id, pid)
    if not saved:
        raise RuntimeError("保存规则计划失败")
    return saved


def update_plan(user_id: str, plan_id: str, *, status: str | None = None, note: str | None = None) -> dict[str, Any] | None:
    if status is not None and status not in PLAN_STATUSES:
        raise ValueError("状态只能是 planned / armed / triggered / canceled / expired。")
    with db_module.write_conn() as conn:
        row = conn.execute("SELECT * FROM rule_trade_plans WHERE id=? AND user_id=?", (plan_id, user_id)).fetchone()
        if not row:
            return None
        new_status = status if status is not None else row["status"]
        new_note = str(note)[:300] if note is not None else (row["note"] or "")
        conn.execute("UPDATE rule_trade_plans SET status=?, note=?, updated_at=? WHERE id=? AND user_id=?", (new_status, new_note, iso_now(), plan_id, user_id))
    return get_plan(user_id, plan_id)


def delete_plan(user_id: str, plan_id: str) -> bool:
    with db_module.write_conn() as conn:
        cur = conn.execute("DELETE FROM rule_trade_plans WHERE id=? AND user_id=?", (plan_id, user_id))
    return bool(cur.rowcount)
