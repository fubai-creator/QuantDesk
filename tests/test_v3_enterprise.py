"""V3 tests: smart-money P&L metrics, exchange-fund sleeve, streaming AI memory and real QMT gateway mapping."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from quantdesk import accounts as acct
from quantdesk import broker_service
from quantdesk import db
from quantdesk import deep
from quantdesk import funds
from quantdesk import service as service_module
from quantdesk.service import QuantService


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "v3_test.db")
    db.init_db()
    return tmp_path / "v3_test.db"


def test_large_order_average_cost_profit_pnl_and_inflow_outflow():
    dates = pd.bdate_range("2026-10-01", periods=30)
    close = np.linspace(9.0, 10.5, 30)
    h = pd.DataFrame({"date": dates.strftime("%Y-%m-%d"), "open": close * 0.995, "high": close + 0.15, "low": close - 0.15, "close": close, "volume": np.full(30, 1_000_000.0), "turnover_rate": np.full(30, 2.0), "amount_wan": close * 1_000_000 * 100 / 10000})
    flows = []
    for i, d in enumerate(h["date"]):
        # alternating +/- days; positive days have rising super/large inflows
        super_net = 800.0 if i % 2 == 0 else -500.0
        large_net = 400.0 if i % 3 else -200.0
        flows.append({"trade_date": str(d), "super_large_net": super_net, "large_net": large_net, "main_net": super_net + large_net})
    price = float(h["close"].iloc[-1])
    chip = deep.compute_chip_and_cost(h, flows, price)
    assert chip["super_avg_cost"] is not None and chip["large_avg_cost"] is not None
    assert chip["super_avg_profit_pct"] == pytest.approx((price / chip["super_avg_cost"] - 1) * 100, abs=0.06)
    assert chip["large_avg_profit_pct"] == pytest.approx((price / chip["large_avg_cost"] - 1) * 100, abs=0.06)
    assert chip["super_avg_pnl_per_share"] == pytest.approx(price - chip["super_avg_cost"], abs=0.002)
    assert chip["large_avg_pnl_per_share"] == pytest.approx(price - chip["large_avg_cost"], abs=0.002)
    assert chip["super_float_pnl_wan"] != 0 and chip["large_float_pnl_wan"] != 0
    assert chip["main_avg_inflow_wan"] > 0 and chip["main_avg_outflow_wan"] < 0
    assert chip["main_inflow_outflow_ratio"] > 0
    assert 0 <= chip["smart_money_score"] <= 100 and chip["smart_money_components"]["basis"] == "20d_large_order_flow_vwap"
    # 60-day fields are populated when enough common history exists (only 20/30 common here => none or subset)
    assert "super_avg_cost_60" in chip


def _fund_row(code, name, change, d5, d10, d20, d60, amount, size, turnover=2.0, lb=1.2, amp=1.8, active=0.55, queue=0.1):
    return {"symbol": code, "code": code[-6:], "name": name, "asset_class": "fund", "fund_type": "ETF", "board": "ETF", "price": 1.0, "prev_close": 1.0, "open": 1.0, "high": None, "low": None, "change_pct": change, "amount_wan": amount, "amount_yi": round(amount / 10000, 3), "turnover_yi": round(amount / 10000, 3), "turnover_rate": turnover, "volume_ratio": lb, "amplitude": amp, "total_cap_yi": size, "size_yi": size, "zdf_d5": d5, "zdf_d10": d10, "zdf_d20": d20, "zdf_d60": d60, "zdf_w52": d60, "zdf_y": d60, "outer_volume": 1000, "inner_volume": 900, "active_buy_ratio": active, "queue_imbalance": queue, "bid5_volume": 500, "ask5_volume": 400, "vwap": 1.0, "quote_time": "20261225150000", "is_t0_possible": False}


def test_exchange_fund_scoring_filters_and_weights():
    rows = [
        _fund_row("sh510300", "沪深300ETF", 0.5, 1.2, 2.0, 3.0, 8.0, 500000, 300),
        _fund_row("sh513100", "纳指ETF", 1.2, 4.0, 6.0, 9.0, 30.0, 80000, 200, active=0.62, queue=0.6),
        _fund_row("sz159915", "创业板ETF", -2.0, -5.0, -6.0, -3.0, -10.0, 200000, 150),
        _fund_row("sh511990", "华宝添益货币ETF", 0.01, 0.02, 0.04, 0.08, 0.2, 900000, 1000),
        _fund_row("sz159999", "小微ETF", 1.0, 1.0, 2.0, 3.0, 4.0, 1000, 1),
        _fund_row("sh518880", "黄金ETF", 2.0, 3.0, 4.0, 5.0, 10.0, 300000, 250),
    ]
    scored = funds.score_funds(rows)
    by = {x["symbol"]: x for x in scored}
    assert by["sh513100"]["eligible"] is True and by["sh513100"]["quant_score"] > by["sh510300"]["quant_score"] > by["sz159915"]["quant_score"]
    assert by["sh513100"]["factors"]["valuation"] is None and by["sh513100"]["pe_ttm"] is None
    assert by["sh511990"]["eligible"] is False and "货币" in by["sh511990"]["reason"]
    assert by["sz159999"]["eligible"] is False and ("成交额不足" in by["sz159999"]["reason"] or "规模不足" in by["sz159999"]["reason"])
    assert funds.fund_type_of("ETF", "沪深300ETF") == "ETF" and funds.fund_type_of("FJ", "华安张江REIT") == "REITs"
    assert funds.FUND_FINAL_WEIGHTS == {"quant": 0.50, "technical": 0.25, "order_flow": 0.13, "chip": 0.12}
    weights = funds.FUND_FINAL_WEIGHTS
    assert sum(weights.values()) == pytest.approx(1.0)


def test_streaming_ai_generator_persists_multi_turn_conversation(temp_db, monkeypatch):
    svc = QuantService()
    monkeypatch.setattr(svc, "build_market_payload", lambda settings: {"meta": {"fetched_at": "2026-12-26T18:08:01+08:00"}})
    monkeypatch.setattr(svc, "_market_context_for_ai", lambda settings: "测试事实数据：盐田港超大单平均成本4.762，平均浮盈9.83%。")
    calls = []

    def fake_stream(**kwargs):
        calls.append(kwargs)
        yield {"type": "delta", "text": "先看大单平均获利，"}
        yield {"type": "delta", "text": "再看风险。"}
        yield {"type": "done", "text": "先看大单平均获利，再看风险。", "provider": "dsh_account", "model": "deepseek-flash", "model_display": "DeepSeek-V4.1-Flash", "elapsed_seconds": 0.4, "usage": {"input_tokens": 100, "output_tokens": 12}}

    monkeypatch.setattr(service_module, "call_llm_stream", fake_stream)
    svc._create_conversation_from_report({"id": "ai_test", "analysis": "初始作战报告", "created_at": "2026-12-26T18:09:30+08:00", "market_fetched_at": "2026-12-26T18:08:01+08:00", "model": "deepseek-flash", "model_display": "DeepSeek-V4.1-Flash", "elapsed_seconds": 1.0, "usage": {"input_tokens": 10, "output_tokens": 5}})
    conv = svc.get_ai_conversation()["conversation"]
    events = list(svc.stream_ai_chat("大单平均获利谁更高？", conv["id"]))
    kinds = [e["type"] for e in events]
    assert kinds[0] == "meta" and kinds.count("delta") == 2 and kinds[-1] == "done"
    assert "".join(e["text"] for e in events if e["type"] == "delta") == "先看大单平均获利，再看风险。"
    # The model receives prior briefing + user question as real multi-turn history.
    sent_messages = calls[0]["messages"]
    assert sent_messages[-1] == {"role": "user", "content": "大单平均获利谁更高？"}
    assert any(m["role"] == "assistant" and m["content"] == "初始作战报告" for m in sent_messages)
    assert "测试事实数据" in calls[0]["system"] and "模型估算" in calls[0]["system"]
    # Second turn includes previous assistant answer (memory).
    events2 = list(svc.stream_ai_chat("那蔚蓝锂芯呢？", conv["id"]))
    assert events2[-1]["type"] == "done"
    sent2 = calls[1]["messages"]
    assert any(m["role"] == "assistant" and "先看大单平均获利" in m["content"] for m in sent2)
    convo = svc.get_ai_conversation(conv["id"])
    assert [m["role"] for m in convo["messages"]] == ["assistant", "user", "assistant", "user", "assistant"]
    assert convo["messages"][-1]["kind"] == "followup" and convo["messages"][-1]["meta"]["elapsed_seconds"] == 0.4
    assert convo["conversation"]["title"].startswith("大单平均获利")


class FakeQmtClient:
    state: dict = {}

    def __init__(self, cfg, timeout=8.0):
        self.cfg = cfg

    def connect(self):
        self.state.setdefault("submitted", [])

    def close(self):
        pass

    def query_asset(self):
        return dict(self.state["asset"])

    def query_positions(self):
        return [dict(x) for x in self.state["positions"]]

    def query_orders(self):
        return [dict(x) for x in self.state["orders"]]

    def query_trades(self):
        return [dict(x) for x in self.state["trades"]]

    def submit_order(self, *, symbol, side, shares, price, remark, order_type="LIMIT"):
        self.state["submitted"].append({"symbol": symbol, "side": side, "shares": shares, "price": price, "remark": remark})
        oid = 9001
        self.state["orders"].append({"account_id": "12345678", "stock_code": "000088.SZ", "order_id": oid, "order_sysid": "SYS1", "order_time": time.time(), "order_type": 23 if side == "buy" else 24, "order_volume": shares, "price_type": 11, "price": price, "traded_volume": 0, "traded_price": 0, "order_status": 50, "status_msg": "已报", "strategy_name": "QuantDesk", "order_remark": remark, "offset_flag": 0, "instrument_name": "盐田港"})
        return oid

    def cancel_order(self, broker_order_id):
        for o in self.state["orders"]:
            if str(o["order_id"]) == str(broker_order_id):
                o["order_status"] = 54
                o["status_msg"] = "已撤"
                return 0
        return -1


def test_qmt_real_account_sync_order_cancel_and_sqlite_mirror(temp_db, tmp_path, monkeypatch):
    qmt_dir = tmp_path / "userdata_mini"
    qmt_dir.mkdir()
    created = acct.create_account({"name": "QMT真实测试", "account_type": "qmt_real", "broker": "测试券商", "account_no": "12345678", "qmt_path": str(qmt_dir), "qmt_account_type": "STOCK"})
    aid = created["id"]
    assert created["account_type"] == "qmt_real" and created["is_simulated"] is False and created["equity"] == 0.0
    assert created["qmt"]["broker_account_masked"] == "****5678" and "account_id" not in created["qmt"]
    assert created["broker_sync"]["connected"] is False
    # Local simulated matching is impossible for a real QMT account.
    with pytest.raises(ValueError, match="官方 QMT 网关"):
        acct.place_order(aid, symbol="sz000088", name="盐田港", side="buy", shares=100, price=5.23)
    # A real order is refused before any broker sync (no fabricated cash/position).
    with pytest.raises(ValueError, match="尚未同步券商"):
        broker_service.submit_qmt_order(aid, symbol="sz000088", name="盐田港", side="buy", shares=100, price=5.23)
    state = {"asset": {"account_id": "12345678", "cash": 100000.0, "available_cash": 100000.0, "frozen_cash": 0.0, "market_value": 0.0, "total_asset": 100000.0}, "positions": [], "orders": [], "trades": [], "submitted": []}
    FakeQmtClient.state = state
    monkeypatch.setattr(broker_service, "QmtClient", FakeQmtClient)
    r = broker_service.sync_qmt_account(aid)
    assert r["ok"] is True and r["account"]["equity"] == 100000.0 and r["account"]["broker_sync"]["connected"] is True
    assert r["account"]["initial_cash"] == 100000.0 and r["account"]["is_simulated"] is False
    assert r["account"]["positions"] == [] and r["account"]["orders"] == []
    stats = db.db_stats()["counts"]
    assert stats["broker_account_snapshots"] == 1 and stats["broker_positions"] == 0
    # Submit real limit order → QMT returns broker id; local order starts submitted, never assumed filled.
    res = broker_service.submit_qmt_order(aid, symbol="sz000088", name="盐田港", side="buy", shares=100, price=5.23, reason="真实测试委托")
    assert res["ok"] is True and str(res["broker_order_id"]) == "9001" and res["status"] == "submitted"
    assert state["submitted"][0]["symbol"] == "sz000088" and state["submitted"][0]["remark"] == res["order_id"]
    acc = acct.get_account(aid)
    assert len(acc["orders"]) == 1 and acc["orders"][0]["status"] == "submitted" and acc["orders"][0]["broker_order_id"] == "9001"
    assert acc["positions"] == [] and acc["fills"] == [] and acc["equity"] == 100000.0  # not filled yet
    # Broker fills the order asynchronously; a sync mirrors real trade + position into SQLite.
    state["orders"][0].update({"order_status": 56, "traded_volume": 100, "traded_price": 5.23, "status_msg": "已成"})
    state["trades"].append({"account_id": "12345678", "stock_code": "000088.SZ", "order_type": 23, "traded_id": "T1001", "traded_time": time.time(), "traded_price": 5.23, "traded_volume": 100, "traded_amount": 523.0, "order_id": 9001, "order_sysid": "SYS1", "order_remark": res["order_id"], "offset_flag": 0, "commission": 5.0, "instrument_name": "盐田港"})
    state["positions"].append({"account_id": "12345678", "stock_code": "000088.SZ", "volume": 100, "can_use_volume": 0, "frozen_volume": 0, "open_price": 5.23, "market_value": 523.0, "avg_price": 5.23, "last_price": 5.23, "instrument_name": "盐田港", "yesterday_volume": 0, "on_road_volume": 0, "direction": 48})
    state["asset"].update({"cash": 99472.0, "available_cash": 99472.0, "market_value": 523.0, "total_asset": 99995.0})
    r2 = broker_service.sync_qmt_account(aid)
    acc = r2["account"]
    assert acc["equity"] == 99995.0 and len(acc["positions"]) == 1
    pos = acc["positions"][0]
    assert pos["symbol"] == "sz000088" and pos["shares"] == 100 and pos["available_shares"] == 0 and pos["avg_cost"] == 5.23
    # QMT positions are marked to the latest available market price in the live cache (which may
    # differ from the broker's last_price field), so assert internal consistency, not a fixed 523.
    assert pos["market_value"] == pytest.approx(100 * pos["last_price"], abs=0.02) and pos["real_position"] is True
    assert acc["orders"][0]["status"] == "filled" and acc["orders"][0]["broker_order_id"] == "9001"
    assert len(acc["fills"]) == 1 and acc["fills"][0]["broker_fill_id"] == "T1001" and acc["fills"][0]["total_fee"] == 5.0
    assert len(acc["broker_trades"]) == 1 and len(acc["broker_orders"]) == 1
    stats = db.db_stats()["counts"]
    assert stats["broker_positions"] == 1 and stats["broker_orders"] == 1 and stats["broker_trades"] == 1
    # A second submitted order can be canceled through QMT; sync mirrors canceled status.
    state["orders"].append({"account_id": "12345678", "stock_code": "002245.SZ", "order_id": 9002, "order_sysid": "SYS2", "order_time": time.time(), "order_type": 23, "order_volume": 100, "price_type": 11, "price": 10.9, "traded_volume": 0, "traded_price": 0, "order_status": 50, "status_msg": "已报", "strategy_name": "QuantDesk", "order_remark": "external", "offset_flag": 0, "instrument_name": "蔚蓝锂芯"})
    r3 = broker_service.sync_qmt_account(aid)
    ext = next(o for o in r3["account"]["orders"] if o["broker_order_id"] == "9002")
    assert ext["source"] == "broker_external" and ext["status"] == "submitted" and ext["symbol"] == "sz002245"
    c = broker_service.cancel_qmt_order(ext["id"], reason="测试撤单")
    assert c["ok"] is True
    acc = acct.get_account(aid)
    canceled = next(o for o in acc["orders"] if o["broker_order_id"] == "9002")
    assert canceled["status"] == "canceled"
    assert db.verify_audit_chain()["ok"] is True
    events = [x["event"] for x in db.list_audit(aid, 100)]
    assert {"account.created", "broker.sync", "order.submitting", "order.submitted", "order.cancel_requested"} <= set(events)
    assert state["submitted"][-1]["symbol"] == "sz000088"
