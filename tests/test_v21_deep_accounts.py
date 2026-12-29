"""V2.1 tests: deep-factor math, SQLite ledger, manual live ledger, automation T+1/target/trailing."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from quantdesk import accounts as acct
from quantdesk import automation
from quantdesk import db
from quantdesk import deep
from quantdesk.config import DEFAULT_SETTINGS


def test_news_rule_lexicon_guardrails():
    assert deep.classify_news("关于回购公司股份方案的公告")["sentiment"] == "positive"
    assert deep.classify_news("关于控股股东股份质押的公告")["risk_level"] == 1
    assert deep.classify_news("控股股东解除质押9700万股")["risk_level"] == 0
    assert "解除质押" in deep.classify_news("控股股东解除质押9700万股")["positive_terms"]
    assert deep.classify_news("关于终止减持计划的公告")["risk_level"] == 0
    assert deep.classify_news("关于公司被立案调查的公告")["risk_level"] == 2
    assert deep.classify_news("2026年度业绩预亏公告")["sentiment"] == "risk"
    # "终止回购" is a genuine negative, even though "回购" is normally positive.
    assert deep.classify_news("关于终止回购公司股份方案的公告")["risk_level"] == 2


def test_news_score_recency_and_severe_block():
    now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    pos_media = [{"title": "某公司中标大额订单并拟回购股份", "published_at": "2026-12-25 10:00:00", "source": "测试媒体", "url": "https://example.test/1"}]
    clean = deep.analyze_news([], pos_media, [], now=now)
    assert clean["positive_count"] == 1 and clean["score"] > 60 and clean["bias"] in {"positive", "neutral"}
    bad_notice = [{"title": "关于公司被立案调查的公告", "published_at": "2026-12-25", "source": "公告", "url": "https://example.test/2"}]
    risky = deep.analyze_news(bad_notice, pos_media, [], now=now)
    assert risky["severe_recent_count"] == 1 and risky["risk_level"] == 2
    assert risky["score"] <= 38 and risky["bias"] == "risk"
    # A stale positive item outside the max-age window must not affect the score.
    old_media = [{**pos_media[0], "published_at": "2026-10-01 10:00:00"}]
    stale = deep.analyze_news([], old_media, [], now=now)
    assert stale["positive_count"] == 0 and stale["score"] == 50.0
    research = [{"title": "季报点评", "published_at": "2026-11-06", "rating": "买入", "institution": "测试证券", "industry": "测试行业"}]
    rated = deep.analyze_news([], [], research, now=now)
    assert rated["analyst_rating"] == "买入" and rated["analyst_bias"] == 1.8 and rated["score"] > 50


def test_minute_heatmap_real_shape_and_poc():
    rows = []
    # 5 sessions, price concentrated near 10.0 with a smaller high-price cluster.
    for d in ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25"]:
        for minute, price, vol in [("09:30", 10.0, 1000), ("09:40", 10.04, 300), ("10:30", 10.02, 900), ("13:20", 10.08, 600), ("14:50", 10.6, 80)]:
            rows.append({"trade_date": d, "minute": minute, "price": price, "volume": vol})
    heat = deep.compute_heatmap(rows, current_price=10.03)
    assert heat["available"] is True and heat["session_count"] == 5
    assert len(heat["matrix_pct"]) == 24 and all(len(row) == 24 for row in heat["matrix_pct"])
    assert heat["max"] if "max" in heat else True
    assert 9.8 <= heat["poc_price"] <= 10.3
    assert heat["value_area_low"] <= heat["poc_price"] <= heat["value_area_high"]
    assert heat["volume_profile_pct"] and max(heat["volume_profile_pct"]) == 100.0
    assert deep.compute_heatmap([], 10.0)["available"] is False


def _history(n=90):
    dates = pd.bdate_range("2026-08-01", periods=n)
    close = np.linspace(8.0, 10.5, n) + np.sin(np.linspace(0, 15, n)) * 0.12
    open_ = close * 0.998
    high = close + 0.18
    low = close - 0.18
    volume = np.linspace(1_000_000, 1_800_000, n)
    amount_wan = volume * close * 100 / 10000.0  # volume assumed in lots for main board
    return pd.DataFrame({"date": dates.strftime("%Y-%m-%d"), "open": open_, "high": high, "low": low, "close": close, "volume": volume, "turnover_rate": np.linspace(1.2, 3.2, n), "amount_wan": amount_wan})


def test_chip_distribution_and_flow_weighted_main_cost():
    h = _history()
    flow = [{"trade_date": str(d), "main_net": 500 + i * 10} for i, d in enumerate(h["date"].tail(20))]
    result = deep.compute_chip_and_cost(h, flow, current_price=float(h["close"].iloc[-1]))
    assert result["available"] is True
    assert 0 <= result["chip_score"] <= 100
    assert result["chip_avg_cost"] > 0 and result["main_cost_estimate"] > 0
    assert result["main_cost_estimate"] >= result["vwap20"] * 0.85
    assert 0 <= result["profit_ratio_pct"] <= 100 and 0 <= result["overhead_supply_pct"] <= 100
    assert result["profit_ratio_pct"] + result["overhead_supply_pct"] == pytest.approx(100.0, abs=0.15)
    assert result["concentration90_width_pct"] > 0
    assert len(result["distribution"]) == 32
    assert sum(x["weight_pct"] for x in result["distribution"]) == pytest.approx(100.0, abs=0.4)
    assert "主力净流入额加权VWAP" in result["main_cost_method"] and result["main_cost_coverage_days"] == 20
    fallback = deep.compute_chip_and_cost(h, [], current_price=float(h["close"].iloc[-1]))
    assert "回退口径" in fallback["main_cost_method"] and fallback["main_cost_estimate"] == fallback["vwap20"]


def test_order_flow_cross_section_and_quote_only_fallback():
    def raw(active, queue, main_today, main_5d, super_today, super_5d, multi=True):
        r = {
            "available": True, "active_buy_ratio": active, "queue_imbalance": queue, "main_net_rate_pct": main_today,
            "main_net_5d_rate_pct": main_5d, "multi_tier_available": multi,
        }
        if multi:
            r.update({"super_intensity_pct": super_today, "window5": {"super_intensity_pct": super_5d, "main_positive_days": 5 if main_5d > 0 else 1, "super_positive_days": 5 if super_5d > 0 else 1, "days": 5}, "flow_accel_pct": 2.0 if main_today > 0 else -1.0})
        return r
    rows = [raw(0.62, 0.5, 9, 6, 7, 5), raw(0.52, 0.1, 4, 3, 2, 1), raw(0.40, -0.5, -2, -2, -3, -2), raw(0.50, 0.0, 1, 1, 0, 0, multi=False)]
    scored = deep.score_order_flow(rows)
    assert all(0 <= x["score"] <= 100 for x in scored)
    assert scored[0]["score"] > scored[1]["score"] > scored[2]["score"]
    assert scored[0]["components"]["data_quality"] == "multi_tier"
    assert scored[3]["components"]["data_quality"] == "quote_plus_snapshot"
    assert scored[0]["bias"] == "strong_inflow" and scored[2]["bias"] == "outflow"


# ---------------------------------------------------------------------------
# SQLite ledger / accounts
# ---------------------------------------------------------------------------
@pytest.fixture()
def temp_ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "quantdesk_test.db")
    monkeypatch.setattr(acct, "_prices_from_market", lambda: {"sz000088": 5.23, "sz002245": 10.9})
    acct.ensure_default_account(100_000.0)
    return tmp_path / "quantdesk_test.db"


def test_sqlite_trade_ledger_fees_t1_and_audit_chain(temp_ledger, monkeypatch):
    # Account snapshots compute "today bought" from now_cn(); pin the clock so this T+1 test is
    # deterministic on any calendar date (trade dates below are 2026-12-28/29).
    monkeypatch.setattr(acct, "now_cn", lambda: datetime(2026, 12, 28, 15, 0, tzinfo=timezone(timedelta(hours=8))))
    created = acct.create_account({"name": "测试模拟", "account_type": "paper", "initial_cash": 100_000.0})
    aid = created["id"]
    assert created["account_type"] == "paper" and created["cash"] == 100_000.0
    res = acct.place_order(aid, symbol="sz000088", name="盐田港", side="buy", shares=100, price=5.23, source="manual", reason="test", trade_date="2026-12-28")
    order_id = res["order_id"]
    assert res["status"] == "filled"
    acc = res["account"]
    assert acc["cash"] == pytest.approx(100_000 - 523.0 - 5.01, abs=0.01)
    assert acc["positions"][0]["shares"] == 100 and acc["positions"][0]["available_shares"] == 0
    assert acc["positions"][0]["avg_cost"] == pytest.approx(528.01 / 100, abs=0.0001)
    # Same-day sell blocked by T+1.
    with pytest.raises(ValueError, match="T\\+1|可卖数量不足"):
        acct.place_order(aid, symbol="sz000088", name="盐田港", side="sell", shares=100, price=5.30, trade_date="2026-12-28")
    # Next day sell consumes FIFO lot and realizes P&L net of fees.
    sold = acct.place_order(aid, symbol="sz000088", name="盐田港", side="sell", shares=100, price=5.50, trade_date="2026-12-29")
    assert sold["status"] == "filled"
    acc2 = sold["account"]
    assert acc2["positions"] == [] and acc2["realized_pnl"] > 15
    assert acc2["equity"] == pytest.approx(100_000 + acc2["realized_pnl"], abs=0.02)
    # Reject invalid lot, insufficient cash, selling without position.
    with pytest.raises(ValueError, match="100 股"):
        acct.place_order(aid, symbol="sz000088", name="盐田港", side="buy", shares=50, price=5.23)
    with pytest.raises(ValueError, match="可用资金不足|风险上限"):
        acct.place_order(aid, symbol="sz000088", name="盐田港", side="buy", shares=100, price=1000.0)
    with pytest.raises(ValueError, match="可卖数量不足"):
        acct.place_order(aid, symbol="sz000088", name="盐田港", side="sell", shares=100, price=5.3, trade_date="2026-12-30")
    chain = db.verify_audit_chain()
    assert chain["ok"] is True and chain["count"] >= 4
    events = [x["event"] for x in db.list_audit(aid, 20)]
    assert "account.created" in events and "order.filled" in events
    # Tampering with a historical audit row must break the hash chain.
    with db.write_conn() as conn:
        conn.execute("UPDATE audit_logs SET payload_json='{}' WHERE account_id=? AND event='order.filled'", (aid,))
    assert db.verify_audit_chain()["ok"] is False


def test_manual_live_is_pending_only_and_confirm_partial_and_cancel(temp_ledger):
    created = acct.create_account({"name": "人工实盘", "account_type": "manual_live", "initial_cash": 50_000.0, "broker": "测试券商", "account_no": "6222021234567890"})
    aid = created["id"]
    assert created["account_no_masked"] == "****7890" and created["broker"] == "测试券商"
    pending = acct.place_order(aid, symbol="sz000088", name="盐田港", side="buy", shares=200, price=5.23, source="manual", reason="manual")
    assert pending["status"] == "pending_manual" and pending["result"] == {"pending": True}
    snap = pending["account"]
    assert snap["positions"] == [] and snap["cash"] == 50_000.0 and snap["pending_orders"] == 1
    oid = pending["order_id"]
    part = acct.confirm_manual_fill(oid, fill_price=5.20, fill_shares=100, note="第一笔回单")
    assert part["status"] == "partial" and part["account"]["positions"][0]["shares"] == 100
    assert part["account"]["pending_orders"] == 0
    full = acct.confirm_manual_fill(oid, fill_price=5.25, fill_shares=100, note="第二笔回单")
    assert full["status"] == "filled" and full["account"]["positions"][0]["shares"] == 200
    assert full["account"]["cash"] < 50_000
    assert abs(full["account"]["positions"][0]["avg_cost"] - 5.2751) < 0.005
    # Cannot confirm or cancel an already filled order.
    with pytest.raises(ValueError, match="只有待人工确认订单"):
        acct.confirm_manual_fill(oid, fill_price=5.25, fill_shares=1)
    with pytest.raises(ValueError, match="只有待人工确认订单"):
        acct.cancel_order(oid)
    # Pending BUY order can be canceled without changing cash/positions.
    p2 = acct.place_order(aid, symbol="sz002245", name="蔚蓝锂芯", side="buy", shares=100, price=10.9)
    before = p2["account"]["cash"]
    canceled = acct.cancel_order(p2["order_id"], reason="测试作废")
    assert canceled["status"] == "canceled" and canceled["account"]["cash"] == before
    # T+1: cannot even create a pending sell on the same day as manual buy confirmation.
    with pytest.raises(ValueError, match="可卖数量不足"):
        acct.place_order(aid, symbol="sz000088", name="盐田港", side="sell", shares=100, price=5.4)
    # Filled order cannot be "canceled".
    with pytest.raises(ValueError, match="只有待人工确认订单"):
        acct.cancel_order(oid)


def test_automation_paper_entry_t1_stop_and_target_trailing(temp_ledger, monkeypatch):
    now1 = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
    now2 = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)
    now3 = datetime(2026, 12, 30, 10, 0, tzinfo=timezone.utc)

    def payload(price):
        return {
            "meta": {"fetched_at": "2026-12-26T17:16:42+08:00"},
            "breadth": {"regime": "risk_off", "regime_label": "冰点防守", "risk_multiplier": 0.4},
            "universe": [{"symbol": "sz000088", "price": price}],
            "advanced": [
                {
                    "symbol": "sz000088", "name": "盐田港", "price": price, "quant_score": 88.0, "technical_score": 90.0, "order_flow_score": 70.0, "chip_score": 75.0, "news_score": 65.0, "final_score": 82.0,
                    "execution_ok": True, "deep": {"order_flow": {"score": 70.0}},
                    "technicals": {"technical_score": 90.0, "atr14": round(price * 0.03, 3), "atr_pct": 3.0, "rsi14": 65.0, "extension_ma20_pct": 8.0, "ma20_slope_5d_pct": 2.0},
                    "raw": {"pe_ttm": 25.0, "main_net_wan": 1500.0, "main_net_5d_wan": 4000.0},
                }
            ],
        }

    state = {"price": 5.0, "now": now1}
    # Account snapshots use the market-clock date for T+1 availability; align it
    # with the synthetic trading dates used by this deterministic test.
    monkeypatch.setattr(acct, "now_cn", lambda: state["now"])
    monkeypatch.setattr(acct, "iso_now", lambda: state["now"].isoformat(timespec="seconds"))

    class FakeService:
        cache = {}

        def build_market_payload(self, settings):
            return payload(state["price"])

    monkeypatch.setattr(automation, "get_service", lambda: FakeService())
    monkeypatch.setattr(automation, "load_settings", lambda: {**DEFAULT_SETTINGS, "capital": 10_000.0, "max_position_pct": 50.0, "risk_per_trade_pct": 5.0, "reward_risk_ratio": 2.0, "min_score": 68.0})
    created = acct.create_account({"name": "自动测试", "account_type": "paper", "initial_cash": 10_000.0})
    aid = created["id"]
    acct.update_automation(aid, {"enabled": True, "allow_risk_off": True, "max_new_positions": 4, "max_position_pct": 50.0, "risk_pct": 5.0, "tp_mode": "half", "trail_pct": 5.0})
    trader = automation.AutoTrader()
    # Day 1: entry at 5.00, size floor to 300 shares (entry high 5.10, stop 4.855, risk/share .245).
    r1 = trader.run_cycle(aid, now=now1)
    rr = r1["accounts"][0]
    assert rr["opened"] == 1 and rr["events"][0]["type"] == "auto_entry"
    acc = acct.get_account(aid, {"sz000088": 5.0})
    assert acc["positions"][0]["shares"] == 300 and acc["positions"][0]["available_shares"] == 0
    bracket = acc["positions"][0]["bracket"]
    assert bracket["stop_price"] == pytest.approx(4.86, abs=0.01) and bracket["target_price"] == pytest.approx(5.58, abs=0.02)
    # Same day stop breach: T+1 blocks sale, position remains.
    state["price"] = 4.60
    r2 = trader.run_cycle(aid, now=now1)
    assert any(e["type"] == "t1_blocked" for e in r2["accounts"][0]["events"])
    acc = acct.get_account(aid, {"sz000088": 4.60})
    assert acc["positions"][0]["shares"] == 300 and acc["positions"][0]["bracket"]["status"] == "active"
    # Next day target hit: sell half (100 shares), move stop to breakeven; 200 remain.
    state["price"] = 5.80
    state["now"] = now2
    r3 = trader.run_cycle(aid, now=now2)
    assert any(e["type"] == "auto_exit" and e["source"] == "auto_target" for e in r3["accounts"][0]["events"])
    acc = acct.get_account(aid, {"sz000088": 5.80})
    assert acc["positions"][0]["shares"] == 200 and acc["positions"][0]["available_shares"] == 200
    assert acc["positions"][0]["bracket"]["target_hit"] is True
    assert acc["positions"][0]["bracket"]["stop_price"] >= 5.01
    assert acc["realized_pnl"] > 0
    assert any(f["source"] == "auto_target" and f["status"] == "filled" for f in acc["orders"])
    # Next day trailing stop hit after prior peak 5.80: rest sold, bracket closed.
    state["price"] = 5.45
    state["now"] = now3
    r4 = trader.run_cycle(aid, now=now3)
    assert any(e["type"] == "auto_exit" and e["source"] == "auto_trailing" for e in r4["accounts"][0]["events"])
    acc = acct.get_account(aid, {"sz000088": 5.45})
    assert acc["positions"] == []
    assert any(f["source"] == "auto_trailing" and f["status"] == "filled" for f in acc["orders"])
    assert db.verify_audit_chain()["ok"] is True


def test_automation_manual_live_only_creates_pending_orders(temp_ledger, monkeypatch):
    now1 = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
    p = {
        "meta": {"fetched_at": "2026-12-26T17:16:42+08:00"},
        "breadth": {"regime": "risk_off", "regime_label": "冰点防守", "risk_multiplier": 0.4},
        "universe": [{"symbol": "sz000088", "price": 5.0}],
        "advanced": [{
            "symbol": "sz000088", "name": "盐田港", "price": 5.0, "quant_score": 88.0, "technical_score": 90.0, "order_flow_score": 70.0, "chip_score": 75.0, "news_score": 65.0, "final_score": 82.0,
            "execution_ok": True, "deep": {"order_flow": {"score": 70.0}},
            "technicals": {"technical_score": 90.0, "atr14": 0.15, "atr_pct": 3.0, "rsi14": 65.0, "extension_ma20_pct": 8.0, "ma20_slope_5d_pct": 2.0},
            "raw": {"pe_ttm": 25.0, "main_net_wan": 1500.0, "main_net_5d_wan": 4000.0},
        }],
    }

    class FakeService:
        cache = {}

        def build_market_payload(self, settings):
            return p

    monkeypatch.setattr(automation, "get_service", lambda: FakeService())
    monkeypatch.setattr(automation, "load_settings", lambda: {**DEFAULT_SETTINGS, "capital": 10_000.0})
    created = acct.create_account({"name": "人工自动", "account_type": "manual_live", "initial_cash": 10_000.0, "broker": "测试券商"})
    aid = created["id"]
    acct.update_automation(aid, {"enabled": True, "allow_risk_off": True, "max_new_positions": 2, "max_position_pct": 25.0, "risk_pct": 1.0, "tp_mode": "half", "trail_pct": 5.0})
    trader = automation.AutoTrader()
    r1 = trader.run_cycle(aid, now=now1)
    rr = r1["accounts"][0]
    assert rr["opened"] == 1 and rr["events"][0]["type"] == "auto_entry" and "待办" in rr["events"][0]["message"]
    acc = acct.get_account(aid, {"sz000088": 5.0})
    assert acc["positions"] == [] and acc["cash"] == 10_000.0
    assert len(acc["orders"]) == 1 and acc["orders"][0]["status"] == "pending_manual" and acc["orders"][0]["source"] == "auto_entry"
    # Second cycle must not duplicate the pending order.
    trader.run_cycle(aid, now=now1)
    acc = acct.get_account(aid, {"sz000088": 5.0})
    assert len(acc["orders"]) == 1
    # No broker automation can turn this into a fill: only manual confirmation does.
    confirmed = acct.confirm_manual_fill(acc["orders"][0]["id"], fill_price=5.0, fill_shares=100)
    assert confirmed["status"] == "filled" and confirmed["account"]["positions"][0]["shares"] == 100
