"""Deterministic automation engine.

PaperBroker: complete round-trip automation (entry, stop, target/trailing, T+1).
Manual live ledger: only creates pending orders for the user to submit in the official broker app,
then confirm the real fill. It never contacts a broker or uses UI automation.
"""

from __future__ import annotations

import math
import threading
from datetime import datetime
from typing import Any

from . import accounts as acct
from . import db
from .config import MAX_RISK_MARKET_EXPOSURE_PCT
from .market import is_trading_time, iso_now, now_cn
from .service import _size_plan, get_service, load_settings


class AutoTrader:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.last_cycle: dict[str, Any] | None = None

    def run_cycle(self, account_id: str | None = None, *, force: bool = False, now: datetime | None = None) -> dict[str, Any]:
        with self.lock:
            now = now or now_cn()
            trading = is_trading_time(now)
            if not trading and not force:
                return {"ran": False, "reason": "非交易时段：实盘规则不会运行；模拟账户可在账户中心点击“演练一次”。", "accounts": [], "time": iso_now()}
            acct.ensure_default_account(float(load_settings()["capital"]))
            service = get_service()
            payload = service.build_market_payload(load_settings())
            prices = {x["symbol"]: float(x["price"]) for x in payload["universe"] if x.get("price") is not None}
            if account_id:
                accounts = [acct.get_account(account_id, prices)]
            else:
                accounts = acct.list_accounts(prices, full=True)
            results: list[dict[str, Any]] = []
            for acc in accounts:
                if acc["account_type"] == "qmt_legacy":
                    continue
                if not acc["automation"]["enabled"]:
                    continue
                if acc["account_type"] == "manual_live" and not trading:
                    results.append({"account_id": acc["id"], "name": acc["name"], "ran": False, "mode": "pending_manual", "reason": "非交易时段：实盘人工账本不生成自动待办单。", "events": [], "simulated": False})
                    continue
                result = self._run_account(acc, payload, prices, trading=trading, force=force, now=now)
                results.append(result)
            out = {
                "ran": True,
                "trading_session": trading,
                "forced_paper_simulation": bool(force and not trading),
                "snapshot_at": payload["meta"]["fetched_at"],
                "time": iso_now(),
                "accounts": results,
                "summary": "；".join(f"{r['name']}：{r.get('message', r.get('reason', ''))}" for r in results) if results else "没有启用自动规则的账户。",
            }
            self.last_cycle = out
            return out

    def _log(self, account_id: str, event: str, payload: dict[str, Any]) -> None:
        with db.write_conn() as conn:
            db.audit(conn, event, account_id, payload)

    def _run_account(self, acc: dict[str, Any], payload: dict[str, Any], prices: dict[str, float], *, trading: bool, force: bool, now: datetime) -> dict[str, Any]:
        aid = acc["id"]
        mode = acc["account_type"]
        sim = mode == "paper"
        simulated_now = bool(force and not trading)
        settings = load_settings()
        breadth = payload["breadth"]
        multiplier = float(breadth["risk_multiplier"])
        today = now.date().isoformat()
        events: list[dict[str, Any]] = []
        opened = closed = 0
        auto = acc["automation"]
        held_names = {p["symbol"]: p for p in acc["positions"]}

        # ---------- 1) Manage exits for brackets created by automated entries ----------
        brackets = acct.list_active_brackets(aid)
        for br in brackets:
            sym = br["symbol"]
            price = prices.get(sym)
            pos = held_names.get(sym)
            if not pos:
                acct.close_bracket(aid, sym)
                continue
            if price is None:
                continue
            # Avoid duplicate pending exit orders for manual-confirm accounts.
            if mode == "manual_live" and any(o["symbol"] == sym and o["side"] == "sell" and o["status"] in {"pending_manual", "partial"} for o in acc.get("orders", [])):
                continue
            available = int(pos.get("available_shares") or 0)
            stop = float(br["stop_price"])
            target = float(br["target_price"])
            target_hit = bool(br["target_hit"])
            peak = max(float(br["peak_price"]), price)
            trail_pct = float(br.get("trail_pct") or auto.get("trail_pct") or 5.0)
            if target_hit and trail_pct > 0:
                trail_stop = round(peak * (1 - trail_pct / 100.0), 2)
                if trail_stop > stop:
                    stop = trail_stop
                    acct.update_bracket(aid, sym, stop_price=stop, peak_price=peak)
            else:
                acct.update_bracket(aid, sym, peak_price=peak)

            exit_reason: str | None = None
            source = ""
            sell_shares = 0
            if price <= stop:
                source = "auto_trailing" if target_hit else "auto_stop"
                exit_reason = f"价格 {price:.2f} 触及止损/移动止损 {stop:.2f}"
                sell_shares = available
            elif not target_hit and price >= target:
                source = "auto_target"
                exit_reason = f"价格 {price:.2f} 达到目标 {target:.2f}"
                if auto.get("tp_mode") == "all":
                    sell_shares = available
                else:
                    half = int(math.floor(available / 2 / 100.0) * 100)
                    sell_shares = half if half >= 100 else available
            if not exit_reason:
                continue
            if sell_shares <= 0:
                events.append({"type": "t1_blocked", "symbol": sym, "name": pos["name"], "message": f"{pos['name']} {exit_reason}，但当日买入受 T+1 限制暂不可卖，下一交易日继续监控。"})
                continue
            try:
                res = acct.place_order(
                    aid, symbol=sym, name=pos["name"], side="sell", shares=int(sell_shares), price=round(price, 2),
                    source=source, reason=f"自动风控：{exit_reason}", trade_date=today,
                )
                closed += 1
                order = res["order_id"]
                events.append({
                    "type": "auto_exit", "symbol": sym, "name": pos["name"], "order_id": order, "source": source, "shares": int(sell_shares),
                    "message": (
                        f"自动{('止盈' if source == 'auto_target' else '止损')}：{pos['name']} {sell_shares} 股 @ {price:.2f}（{exit_reason}），模拟已成交。"
                        if sim
                        else f"实盘人工待办：{pos['name']} {sell_shares} 股 @ {price:.2f}（{exit_reason}）。请在券商官方 App 提交后回填成交。"
                    ),
                })
            except Exception as exc:  # noqa: BLE001
                events.append({"type": "exit_failed", "symbol": sym, "name": pos["name"], "message": f"{pos['name']} 自动退出未执行：{exc}"})

        # Refresh cash/lots after exits.
        acc = acct.get_account(aid, prices)
        held_names = {p["symbol"]: p for p in acc["positions"]}
        pending_buy = [o for o in acc.get("orders", []) if o["status"] in {"pending_manual", "partial"} and o["side"] == "buy"]
        pending_buy_syms = {o["symbol"] for o in pending_buy}
        pending_sell_syms = {o["symbol"] for o in acc.get("orders", []) if o["status"] in {"pending_manual", "partial"} and o["side"] == "sell"}
        # Anti-churn: if an automated stop/target/trailing exit has filled today,
        # do not re-enter the same symbol later the same session.
        reentry_blocked = {
            o["symbol"]
            for o in acc.get("orders", [])
            if o["side"] == "sell" and o["source"] in {"auto_stop", "auto_target", "auto_trailing"} and o["status"] == "filled"
            and str(o.get("filled_at") or o.get("created_at") or "")[:10] == today
        }
        # ---------- 2) New entries ----------
        allow_new = not (breadth["regime"] == "risk_off" and not auto["allow_risk_off"])
        config_max = int(auto["max_new_positions"])
        effective_max = max(1, min(config_max, int(round(config_max * multiplier))))
        slots = max(0, effective_max - len(held_names) - len(pending_buy))
        blocked_note = ""
        if not allow_new:
            blocked_note = "市场处于冰点防守且未授权冰点试错：仅管理已有持仓，不自动新开仓。"
        elif slots <= 0:
            blocked_note = f"自动持仓名额已满（{len(held_names)} 只持仓 + {len(pending_buy)} 笔待办；冰点/当前温度下最多 {effective_max} 只）。"

        if allow_new and slots > 0:
            settings_for_account = {
                **settings,
                "capital": max(float(acc["equity"]), 1000.0),
                "risk_per_trade_pct": float(auto["risk_pct"]),
                "max_position_pct": float(auto["max_position_pct"]),
                "max_positions": effective_max,
                "min_score": float(settings["min_score"]),
            }
            equity = max(float(acc["equity"]), 1000.0)
            total_cap = equity * MAX_RISK_MARKET_EXPOSURE_PCT / 100.0 * multiplier
            remaining = max(0.0, total_cap - float(acc["market_value"]))
            candidates = [x for x in payload["advanced"] if x.get("execution_ok") and (x.get("final_score") or 0) >= float(settings["min_score"])]
            for item in candidates:
                if slots <= 0:
                    break
                sym = item["symbol"]
                if sym in held_names or sym in pending_buy_syms or sym in pending_sell_syms:
                    continue
                if sym in reentry_blocked:
                    events.append({"type": "entry_cooldown", "symbol": sym, "name": item["name"], "message": f"{item['name']} 当日已触发自动退出，为避免追涨杀跌的来回磨损，本交易日不再自动追回。"})
                    continue
                price = float(item["price"])
                plan = _size_plan(item, settings_for_account, multiplier, remaining_exposure=remaining)
                if not plan or plan["shares"] <= 0:
                    continue
                # Automated entry only inside the published entry zone. Never chase a gap above entry_high.
                if price > plan["entry_high"] or price < plan["entry_low"]:
                    events.append({"type": "entry_wait", "symbol": sym, "name": item["name"], "message": f"{item['name']} 现价 {price:.2f} 不在自动入场区 {plan['entry_low']:.2f}–{plan['entry_high']:.2f}，继续等待。"})
                    continue
                # Use a marketable limit at the latest snapshot price; paper fill is immediate. Manual ledger creates a pending ticket.
                order_price = round(price, 2)
                try:
                    res = acct.place_order(
                        aid, symbol=sym, name=item["name"], side="buy", shares=int(plan["shares"]), price=order_price,
                        source="auto_entry", reason=f"自动入场：综合分 {item['final_score']}（基础 {item['quant_score']} / 技术 {item['technical_score']} / 订单流 {item['deep']['order_flow']['score']}），{breadth['regime_label']} 乘数×{multiplier}", plan=plan, trade_date=today,
                    )
                except Exception as exc:  # noqa: BLE001
                    events.append({"type": "entry_failed", "symbol": sym, "name": item["name"], "message": f"{item['name']} 自动入场未执行：{exc}"})
                    continue
                opened += 1
                slots -= 1
                held_names[sym] = {"symbol": sym}
                pending_buy_syms.add(sym)
                remaining = max(0.0, remaining - plan["estimated_amount"])
                order_id = res["order_id"]
                events.append({
                    "type": "auto_entry", "symbol": sym, "name": item["name"], "order_id": order_id, "shares": int(plan["shares"]), "price": order_price, "plan": plan,
                    "message": (
                        f"自动入场：{item['name']} {plan['shares']} 股 @ {order_price:.2f}（区间 {plan['entry_low']:.2f}–{plan['entry_high']:.2f}，止损 {plan['stop_loss']:.2f}，目标 {plan['target_price']:.2f}）。模拟已成交并挂出虚拟止损/止盈监控。"
                        if sim
                        else f"实盘人工待办：{item['name']} 买入 {plan['shares']} 股，限价 {order_price:.2f}（区间 {plan['entry_low']:.2f}–{plan['entry_high']:.2f}，止损 {plan['stop_loss']:.2f}）。请在券商官方 App 提交，成交后回填。"
                    ),
                })

        # ---------- 3) Persist run status + audit ----------
        bits: list[str] = []
        if opened:
            bits.append(f"新开 {opened} 笔")
        if closed:
            bits.append(f"退出 {closed} 笔")
        if blocked_note:
            bits.append(blocked_note)
        if simulated_now:
            bits.append("当前为非交易时段，使用最近快照进行模拟演练（不代表可成交价）。")
        if not bits:
            bits.append("本周期无新开仓或退出；已有持仓继续由止损/目标/移动止损规则监控。")
        message = "；".join(bits)
        acct.set_automation_message(aid, message, last_run=iso_now())
        if events or opened or closed:
            self._log(
                aid, "automation.cycle",
                {"ran_at": iso_now(), "mode": mode, "simulated": simulated_now, "opened": opened, "closed": closed, "events": [e["message"] for e in events], "snapshot_at": payload["meta"]["fetched_at"], "is_forced_simulation": bool(force)},
            )
        return {
            "account_id": aid, "name": acc["name"], "ran": True, "mode": "paper_auto" if sim else "manual_pending", "simulated": simulated_now,
            "events": events, "opened": opened, "closed": closed, "message": message, "effective_max_positions": effective_max,
            "equity": acc["equity"], "cash": acc["cash"], "positions": len(held_names),
        }


_AUTO: AutoTrader | None = None
_AUTO_LOCK = threading.Lock()


def get_autotrader() -> AutoTrader:
    global _AUTO
    with _AUTO_LOCK:
        if _AUTO is None:
            _AUTO = AutoTrader()
        return _AUTO
