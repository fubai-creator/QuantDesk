"""Broker-native conditional order workbench.

QuantDesk does NOT send these orders anywhere. It translates the current quant plan into
fill-in instructions for a broker's own conditional-order / stop-loss / take-profit /
trailing-stop engine. The broker platform watches the market and executes on its side;
the user records the local status (armed/triggered/canceled) for discipline and audit.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import uuid
from typing import Any

from . import db
from .market import iso_now

STATUS_LABEL = {"draft": "待你在券商设置", "armed": "已在券商设置", "triggered": "已触发/已成交", "canceled": "已取消/作废", "expired": "已过期"}
SIDE_LABEL = {"buy": "买入", "sell": "卖出"}
RULE_LABEL = {"buy_dip": "低吸买入（区间条件）", "stop_loss": "止损卖出（保护）", "take_profit": "目标止盈（全仓）"}
BROKER_FUNCTION = {"buy_dip": "到价买入 / 区间买入 / 智能买入", "stop_loss": "止盈止损 / 止损卖出", "take_profit": "止盈卖出 / 止盈止损"}


def _leg(*, group_id: str, title: str, snapshot_at: str, item: dict[str, Any], rule_type: str, sort_order: int, **kw: Any) -> dict[str, Any]:
    now = iso_now()
    return {
        "id": "cond_" + uuid.uuid4().hex[:12], "group_id": group_id, "group_title": title, "market_fetched_at": snapshot_at,
        "symbol": item["symbol"], "code": item["code"], "name": item["name"], "rule_type": rule_type, "rule_label": RULE_LABEL[rule_type],
        "broker_function": BROKER_FUNCTION[rule_type], "side": kw["side"], "trigger_type": kw["trigger_type"], "trigger_text": kw["trigger_text"],
        "trigger_price": kw.get("trigger_price"), "trigger_low": kw.get("trigger_low"), "trigger_high": kw.get("trigger_high"), "limit_price": kw.get("limit_price"),
        "price_type": kw.get("price_type", "限价"), "shares": int(kw["shares"]), "validity": kw["validity"], "activate_at": kw.get("activate_at"), "trail_pct": kw.get("trail_pct"),
        "broker_instruction": kw["broker_instruction"], "risk_note": kw["risk_note"], "params": kw.get("params") or {}, "status": "draft", "broker": "", "broker_ref": "", "note": "",
        "sort_order": sort_order, "created_at": now, "updated_at": now, "armed_at": None, "triggered_at": None,
    }


def build_legs(payload: dict[str, Any], group_id: str, title: str) -> list[dict[str, Any]]:
    snapshot_at = payload["meta"].get("fetched_at") or ""
    legs: list[dict[str, Any]] = []
    order = 0
    for idx, item in enumerate(payload.get("action_plan") or [], start=1):
        p = item.get("plan") or {}
        if not p or not p.get("shares"):
            continue
        code, name, sym = item["code"], item["name"], item["symbol"]
        price = float(item.get("price") or p.get("reference_price") or 0)
        entry_low, entry_high = float(p["entry_low"]), float(p["entry_high"])
        stop, target, shares = float(p["stop_loss"]), float(p["target_price"]), int(p["shares"])
        target_pct, stop_pct, rr = p.get("target_return_pct"), p.get("stop_distance_pct"), p.get("reward_risk_ratio")
        # 1) Entry condition (buy side) — broker may only support single-side price triggers.
        order += 1
        legs.append(_leg(group_id=group_id, title=title, snapshot_at=snapshot_at, item=item, rule_type="buy_dip", sort_order=order, side="buy", trigger_type="price_range",
            trigger_text=f"{entry_low:.2f} ≤ 最新价 ≤ {entry_high:.2f}", trigger_low=entry_low, trigger_high=entry_high, limit_price=entry_high, price_type="限价（不高于触发/区间上沿）", shares=shares,
            validity="下一交易日有效 / 当日有效（以券商可选为准，不追高过期作废）",
            broker_instruction=f"券商App→条件单/智能交易→到价买入/区间买入。证券：{code} {name}；触发条件：最新价在 {entry_low:.2f}–{entry_high:.2f} 区间（若只能设单边“≤”，触发价填 {entry_high:.2f}，并在备注写明只在区间内低吸）；委托价：{entry_high:.2f} 元限价（或区间内限价）；数量：{shares} 股；有效期：下一交易日/当日有效。",
            risk_note=f"仅当开盘不高于 {entry_high:.2f} 且不跌破 {entry_low:.2f} 时启用；若开盘 < {entry_low:.2f}（走弱/破下沿）或 > {entry_high:.2f}（追高）则不启用。已持仓勿重复挂买入。当前参考价 {price:.2f}，冰点期不满仓、不摊低成本。",
            params={"entry_low": entry_low, "entry_high": entry_high, "reference_price": price, "priority": idx, "capture": "limit"}))
        # 2) Protective stop (sell side, full position).
        order += 1
        legs.append(_leg(group_id=group_id, title=title, snapshot_at=snapshot_at, item=item, rule_type="stop_loss", sort_order=order, side="sell", trigger_type="price_lte",
            trigger_text=f"最新价 ≤ {stop:.2f}", trigger_price=stop, limit_price=stop, price_type="限价或对手价/市价保护（券商支持时优先对手价保护）", shares=shares,
            validity="持仓期间有效 / 长期有效（以券商上限为准）",
            broker_instruction=f"券商App→条件单→止盈止损/止损卖出。证券：{code} {name}；触发条件：最新价 ≤ {stop:.2f} 元；委托价：{stop:.2f} 元限价，若券商支持“对手价/市价保护”优先选之；数量：{shares} 股（全仓）；有效期：持仓期间/长期有效。",
            risk_note=f"止损距离 -{stop_pct:.2f}%，触发后最大亏损约 ¥{p.get('max_loss', 0):,.0f}（未计滑点）。跳空低开/跌停/停牌可能无法成交或成交价更低；若先手动卖出或止盈成交，立即撤销本止损。止损是保护，不是保证。",
            params={"stop_loss": stop, "stop_distance_pct": stop_pct, "plan_max_loss": p.get("max_loss")}))
        # 3) Fixed target take-profit (sell side, full position) — safest broker-native exit.
        order += 1
        legs.append(_leg(group_id=group_id, title=title, snapshot_at=snapshot_at, item=item, rule_type="take_profit", sort_order=order, side="sell", trigger_type="price_gte",
            trigger_text=f"最新价 ≥ {target:.2f}", trigger_price=target, limit_price=target, price_type="限价或对手价/市价保护（券商支持时优先对手价）", shares=shares,
            validity="持仓期间有效 / 30自然日（以券商上限为准）",
            broker_instruction=f"券商App→条件单→止盈卖出/止盈止损。证券：{code} {name}；触发条件：最新价 ≥ {target:.2f} 元；委托价：{target:.2f} 元限价，或对手价；数量：{shares} 股（全仓）；有效期：持仓期间/30自然日。与止损同时挂；先触发者成交后，请撤销另一条未成交条件单。",
            risk_note=f"固定止盈空间 +{target_pct:.2f}%（相对区间上沿），RR {rr}。默认“固定目标全卖”是兼容多数券商条件单的可靠方案；若券商支持“回落卖出/移动止盈”，可二选一替换本条：达到 {target:.2f} 后，自最高价回落 3% 卖出全部（不要与固定止盈同时启用，以免重复委托）。部分券商还有“达到目标价后启动回落卖出”，按实际情况选择。",
            params={"target_price": target, "target_return_pct": target_pct, "reward_risk_ratio": rr, "alternative_trailing_pct": 3.0, "alternative": "fixed_take_profit_or_trailing_after_target_not_both"}))
    return legs


def _row_to_leg(row: Any) -> dict[str, Any]:
    d = dict(row)
    try:
        d["params"] = json.loads(d.get("params_json") or "{}")
    except ValueError:
        d["params"] = {}
    d.pop("params_json", None)
    d["status_label"] = STATUS_LABEL.get(d["status"], d["status"])
    d["side_label"] = SIDE_LABEL.get(d["side"], d["side"])
    return d


_WRITE_FIELDS = ["rule_label", "broker_function", "trigger_text", "trigger_price", "trigger_low", "trigger_high", "limit_price", "price_type", "shares", "validity", "activate_at", "trail_pct", "broker_instruction", "risk_note", "params_json", "sort_order"]


def ensure_package(payload: dict[str, Any], *, force: bool = False) -> dict[str, Any]:
    """Create or refresh the broker conditional-order package for the current snapshot.

    Existing armed/triggered/canceled statuses for the same snapshot are preserved by
    (symbol, rule_type) so regenerating text does not silently reset user confirmations.
    """

    snapshot_at = str(payload["meta"].get("fetched_at") or "")
    settings = payload.get("settings") or {}
    sig = hashlib.sha1(json.dumps({"snapshot": snapshot_at, "settings": settings}, sort_keys=True).encode()).hexdigest()[:10]
    group_id = f"cg_{sig}"
    title = f"今日券商条件单 · {snapshot_at[:16].replace('T', ' ')}"
    with db.read_conn() as conn:
        existing = [dict(r) for r in conn.execute("SELECT * FROM conditional_rules WHERE group_id=? ORDER BY sort_order,id", (group_id,)).fetchall()]
    if existing and not force:
        return {"group_id": group_id, "title": title, "reused": True}
    legs = build_legs(payload, group_id, title)
    if not legs:
        raise ValueError("当前没有可生成条件单的A股入选计划（可能为空仓/无候选/参数过严）。可调整策略参数或等待下一次快照；不会为未入选标的自作主张生成买卖规则。")
    now = iso_now()
    with db.write_conn() as conn:
        old_by_key = {(r["symbol"], r["rule_type"]): r for r in existing}
        new_keys = {(x["symbol"], x["rule_type"]) for x in legs}
        # Remove stale legs that are still drafts only; never silently delete armed/triggered history.
        for r in existing:
            if (r["symbol"], r["rule_type"]) not in new_keys and r["status"] == "draft":
                conn.execute("DELETE FROM conditional_rules WHERE id=?", (r["id"],))
        for x in legs:
            old = old_by_key.get((x["symbol"], x["rule_type"]))
            if old:
                # preserve identity/status/confirmation; refresh plan-derived fields
                x["id"] = old["id"]; x["status"] = old["status"]; x["broker"] = old["broker"]; x["broker_ref"] = old["broker_ref"]; x["note"] = old["note"]; x["armed_at"] = old["armed_at"]; x["triggered_at"] = old["triggered_at"]; x["created_at"] = old["created_at"]
                conn.execute(
                    "UPDATE conditional_rules SET group_title=?,market_fetched_at=?,rule_label=?,broker_function=?,trigger_type=?,trigger_text=?,trigger_price=?,trigger_low=?,trigger_high=?,limit_price=?,price_type=?,shares=?,validity=?,activate_at=?,trail_pct=?,broker_instruction=?,risk_note=?,params_json=?,sort_order=?,updated_at=? WHERE id=?",
                    (title, snapshot_at, x["rule_label"], x["broker_function"], x["trigger_type"], x["trigger_text"], x["trigger_price"], x["trigger_low"], x["trigger_high"], x["limit_price"], x["price_type"], x["shares"], x["validity"], x["activate_at"], x["trail_pct"], x["broker_instruction"], x["risk_note"], json.dumps(x["params"], ensure_ascii=False), x["sort_order"], now, old["id"]),
                )
            else:
                conn.execute(
                    """INSERT INTO conditional_rules(id,group_id,group_title,market_fetched_at,symbol,code,name,rule_type,rule_label,broker_function,side,trigger_type,trigger_text,trigger_price,trigger_low,trigger_high,limit_price,price_type,shares,validity,activate_at,trail_pct,broker_instruction,risk_note,params_json,status,sort_order,created_at,updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (x["id"], group_id, title, snapshot_at, x["symbol"], x["code"], x["name"], x["rule_type"], x["rule_label"], x["broker_function"], x["side"], x["trigger_type"], x["trigger_text"], x["trigger_price"], x["trigger_low"], x["trigger_high"], x["limit_price"], x["price_type"], x["shares"], x["validity"], x["activate_at"], x["trail_pct"], x["broker_instruction"], x["risk_note"], json.dumps(x["params"], ensure_ascii=False), "draft", x["sort_order"], now, now),
                )
        db.audit(conn, "conditional.generated", None, {"group_id": group_id, "title": title, "snapshot": snapshot_at, "legs": len(legs), "symbols": sorted({x["symbol"] for x in legs}), "force": force, "note": "local fill-in checklist only; no broker instruction sent"})
    return {"group_id": group_id, "title": title, "reused": False}


def workspace(payload: dict[str, Any], group_id: str | None = None) -> dict[str, Any]:
    """Return latest (or specified) conditional-order group and aggregate status counts."""

    with db.read_conn() as conn:
        groups = [dict(r) for r in conn.execute("SELECT group_id, MAX(group_title) AS title, MAX(market_fetched_at) AS market_fetched_at, MAX(created_at) AS created_at, COUNT(*) AS legs, SUM(CASE WHEN status='armed' THEN 1 ELSE 0 END) AS armed FROM conditional_rules GROUP BY group_id ORDER BY created_at DESC LIMIT 8").fetchall()]
    if not groups:
        ensure_package(payload)
        return workspace(payload, group_id)
    target = group_id or groups[0]["group_id"]
    if not any(g["group_id"] == target for g in groups):
        ensure_package(payload)
        return workspace(payload)
    with db.read_conn() as conn:
        rows = conn.execute("SELECT * FROM conditional_rules WHERE group_id=? ORDER BY sort_order,id", (target,)).fetchall()
    legs = [_row_to_leg(r) for r in rows]
    # update counts on selected group
    for g in groups:
        if g["group_id"] == target:
            g["legs"] = len(legs)
            g["armed"] = sum(1 for x in legs if x["status"] == "armed")
    counts = {k: sum(1 for x in legs if x["status"] == k) for k in STATUS_LABEL}
    per_symbol: dict[str, dict[str, Any]] = {}
    for x in legs:
        p = per_symbol.setdefault(x["symbol"], {"symbol": x["symbol"], "code": x["code"], "name": x["name"], "legs": 0, "armed": 0, "triggered": 0, "statuses": {}})
        p["legs"] += 1; p["statuses"][x["status"]] = p["statuses"].get(x["status"], 0) + 1
        if x["status"] == "armed":
            p["armed"] += 1
        if x["status"] == "triggered":
            p["triggered"] += 1
    group = next(g for g in groups if g["group_id"] == target)
    return {
        "group": {**group, "status_counts": counts, "buy_legs": sum(1 for x in legs if x["side"] == "buy"), "sell_legs": sum(1 for x in legs if x["side"] == "sell"), "symbol_count": len(per_symbol), "setting_progress": {"armed": counts["armed"], "triggered": counts["triggered"], "total": len(legs)}},
        "legs": legs, "per_symbol": list(per_symbol.values()), "groups": groups,
        "settings": payload.get("settings"), "market_fetched_at": payload["meta"].get("fetched_at"),
        "status_labels": STATUS_LABEL, "execution_mode": "broker_native_conditional_orders",
        "disclaimer": "QuantDesk只生成并保存券商条件单填写清单与你的本地确认状态，不向任何券商发送指令、不读取券商条件单状态、不保证券商支持某类条件单或成交。实际自动盯盘与触发成交由你券商平台执行，规则与费用以券商为准。",
    }


def update_leg_status(leg_id: str, *, status: str, broker: str | None = None, broker_ref: str | None = None, note: str | None = None) -> dict[str, Any]:
    if status not in STATUS_LABEL:
        raise ValueError("无效的条件单状态")
    now = iso_now()
    with db.write_conn() as conn:
        row = conn.execute("SELECT * FROM conditional_rules WHERE id=?", (leg_id,)).fetchone()
        if not row:
            raise KeyError("条件单规则不存在")
        old = row["status"]
        armed_at = row["armed_at"]
        triggered_at = row["triggered_at"]
        if status == "armed" and not armed_at:
            armed_at = now
        if status == "triggered":
            triggered_at = now
            if not armed_at:
                armed_at = now
        if status == "draft":
            armed_at = None; triggered_at = None
        new_broker = row["broker"] if broker is None else str(broker).strip()[:60]
        new_ref = row["broker_ref"] if broker_ref is None else str(broker_ref).strip()[:80]
        new_note = row["note"] if note is None else str(note).strip()[:300]
        conn.execute("UPDATE conditional_rules SET status=?,broker=?,broker_ref=?,note=?,armed_at=?,triggered_at=?,updated_at=? WHERE id=?", (status, new_broker, new_ref, new_note, armed_at, triggered_at, now, leg_id))
        db.audit(conn, "conditional.status", None, {"leg_id": leg_id, "group_id": row["group_id"], "symbol": row["symbol"], "code": row["code"], "rule_type": row["rule_type"], "from": old, "to": status, "broker": new_broker, "broker_ref": new_ref, "note": new_note})
    return {"leg_id": leg_id, "status": status, "status_label": STATUS_LABEL[status]}


def export_group(payload: dict[str, Any], *, group_id: str | None = None, fmt: str = "txt") -> tuple[str, str, str]:
    ws = workspace(payload, group_id)
    group, legs = ws["group"], ws["legs"]
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["分组", "规则序号", "规则类型", "券商功能", "方向", "证券代码", "证券名称", "触发条件", "触发价/区间下沿", "触发区间上沿", "委托价", "委托价类型", "数量(股)", "有效期", "券商App填写步骤", "风控备注", "本地状态", "券商App", "条件单编号/备注"])
        for x in legs:
            w.writerow([group["title"], x["sort_order"], x["rule_label"], x["broker_function"], x["side_label"], x["symbol"], x["name"], x["trigger_text"], x["trigger_low"] if x["trigger_low"] is not None else x["trigger_price"], x["trigger_high"], x["limit_price"], x["price_type"], x["shares"], x["validity"], x["broker_instruction"], x["risk_note"], x["status_label"], x["broker"], " ".join(y for y in [x["broker_ref"], x["note"]] if y)])
        return "\ufeff" + buf.getvalue(), "text/csv; charset=utf-8", f"QuantDesk_券商条件单_{group['market_fetched_at'][:10].replace('-', '')}.csv"
    lines = [
        f"【量策 QuantDesk · 券商条件单填写清单】{group['title']}",
        f"行情快照：{group['market_fetched_at']} ｜ 规则数：{len(legs)} ｜ 合计涉及 {ws['group']['symbol_count']} 只A股",
        "说明：本清单不是券商委托。请在券商官方App的条件单/智能交易中逐条手动填写；自动盯盘、触发与成交由券商平台执行。",
        "=" * 72,
    ]
    for sym_item in ws["per_symbol"]:
        sl = [x for x in legs if x["symbol"] == sym_item["symbol"]]
        lines.append(f"\n■ {sym_item['name']}（{sym_item['symbol']}）｜共{len(sl)}条")
        for x in sl:
            lines += [
                f"\n[{x['sort_order']}] {x['rule_label']} · {x['side_label']} · {x['shares']}股 · 券商功能：{x['broker_function']}",
                f"  触发条件：{x['trigger_text']}；委托价：{x['limit_price']} 元（{x['price_type']}）",
                f"  有效期：{x['validity']}",
                f"  怎么填：{x['broker_instruction']}",
                f"  风控备注：{x['risk_note']}",
                f"  本地状态：{x['status_label']}" + (f"（{x['broker']}）" if x["broker"] else ""),
            ]
    lines += ["\n" + "=" * 72, "【下单前检查】",
        "□ 买入条件单只对未持仓的标的启用；已持仓勿重复买入。",
        "□ 止损与止盈卖出数量均按全仓设置；任一先成交后，请立即撤销另一条未成交条件单，避免数量冲突/废单。",
        "□ 条件单可能因涨跌停、停牌、跳空、集合竞价、券商规则而无法成交或成交价偏离；不保证收益。",
        "□ 不支持“区间买入”的券商：只用“到价买入”设触发≤区间上沿，并自行确认只在区间内低吸；不支持“止盈止损/条件单”的券商：只能用到价提醒后手动，本清单不构成自动交易。",
        "□ 本清单由QuantDesk根据量化模型生成，不构成投资建议；真实盈亏与规则适用性由你及券商平台承担。"]
    return "\n".join(lines), "text/plain; charset=utf-8", "QuantDesk_券商条件单.txt"
