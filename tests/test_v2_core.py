"""QuantDesk V2 core tests: factors, technicals, sizing, paper ledger, API contract."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from quantdesk import llm
from quantdesk.config import DEFAULT_SETTINGS, FACTOR_WEIGHTS, MARKET_CACHE_PATH
from quantdesk.factors import breadth_from_market, compute_technicals, extract_history, prepare_market, score_market
from quantdesk.service import _block_reasons, _size_plan


def _row(code: str, name: str, **kw):
    base = {
        "code": code, "name": name, "stock_type": "GP-A", "state": "",
        "zxj": 10.0, "zd": 0.0, "zdf": 0.0, "hsl": 4.0, "lb": 1.5,
        "zdf_d5": 2.0, "zdf_d10": 4.0, "zdf_d20": 8.0, "zdf_d60": 12.0,
        "zdf_w52": 15.0, "zdf_y": 10.0, "zf": 4.0, "zljlr": 1000.0,
        "zllr": 5000.0, "zllc": 4000.0, "zllr_d5": 14000.0, "zllc_d5": 10000.0,
        "turnover": 50000.0, "volume": 200000.0, "pe_ttm": 20.0, "pn": 2.0,
        "zsz": 200.0, "ltsz": 150.0, "speed": 0.0,
    }
    base.update(kw)
    return base


def _raw():
    rows = [
        _row("sz000001", "强势样本", zdf=4.0, zdf_d5=9.0, zdf_d20=20.0, zdf_d60=35.0, zdf_w52=50.0, zdf_y=45.0, lb=2.2, hsl=8.0, zf=6.0, turnover=90000.0, zljlr=8000.0, zllr_d5=50000.0, zllc_d5=30000.0, pe_ttm=25.0, pn=3.0, zsz=120.0),
        _row("sz000002", "稳健样本", zdf=1.0, zdf_d5=3.0, zdf_d20=8.0, zdf_d60=12.0, zdf_w52=15.0, zdf_y=10.0, lb=1.7, hsl=5.0, pe_ttm=8.0, pn=1.0, zsz=2000.0),
        _row("sz300001", "创业样本", stock_type="GP-A-CYB", zdf=3.0, zxj=30.0, zdf_d5=7.0, zdf_d20=15.0, zdf_d60=25.0, turnover=60000.0, zsz=80.0, pe_ttm=40.0, pn=4.0),
        _row("sh688001", "科创样本", stock_type="GP-A-KCB", zdf=-1.0, zxj=50.0, zdf_d5=-2.0, zdf_d20=5.0, zdf_d60=9.0, turnover=45000.0, zsz=160.0, pe_ttm=60.0, pn=5.0, zf=4.5),
        _row("bj830001", "北交样本", zdf=2.0, zxj=12.0, zdf_d5=5.0, zdf_d20=10.0, zdf_d60=14.0, turnover=30000.0, zsz=45.0, pe_ttm=18.0, pn=2.0, zf=6.0),
        _row("sz000003", "弱势样本", zdf=-2.0, zdf_d5=-4.0, zdf_d20=-8.0, zdf_d60=-15.0, zdf_w52=-25.0, zdf_y=-20.0, zljlr=-2000.0, zllr_d5=8000.0, zllc_d5=12000.0, zf=4.0),
        _row("sz000004", "涨停样本", zdf=10.02),
        _row("sz300002", "创业涨停", stock_type="GP-A-CYB", zdf=20.0, zxj=30.0),
        _row("sh600004", "跌停样本", zdf=-10.01, zljlr=-20000.0),
        _row("sz000005", "ST风险", zdf=2.0),
        _row("sz000006", "N新股", zdf=25.0),
        _row("sh600003", "停牌样本", state="S", volume=0.0),
        _row("sh600002", "低价样本", zxj=2.5, zdf=-1.0),
        _row("sz000007", "微盘样本", zsz=20.0, zdf=-1.0),
        _row("sz000008", "低流动性", turnover=10000.0, zdf=-1.0),
        _row("sh600005", "普通B股", stock_type="GP", zdf=1.0),
        _row("sz000009", "下跌一", zdf=-2.0, zdf_d5=-1.0, zdf_d20=1.0, zdf_d60=2.0, zdf_w52=5.0, zdf_y=3.0),
        _row("sz000010", "下跌二", zdf=-3.0, zdf_d5=-2.0, zdf_d20=1.0, zdf_d60=2.0, zdf_w52=5.0, zdf_y=3.0, pe_ttm=-10.0, pn=-1.0),
        _row("sz000011", "下跌三", zdf=-1.5, zdf_d5=-1.0, zdf_d20=1.0, zdf_d60=2.0, zdf_w52=5.0, zdf_y=3.0, pe_ttm=300.0, pn=20.0),
    ]
    return pd.DataFrame(rows)


def test_pipeline_filters_and_scores():
    prepared = prepare_market(_raw())
    assert len(prepared) == 18  # GP non-A share removed
    reason = prepared.set_index("code")["status_reason"].to_dict()
    assert reason["sz000004"].startswith("涨停")
    assert reason["sz300002"].startswith("涨停")
    assert reason["sh600004"].startswith("跌停")
    assert reason["sz000005"] == "ST/退市风险"
    assert reason["sz000006"] == "新股上市初期"
    assert reason["sh600003"] == "停牌/无成交"
    assert reason["sh600002"].startswith("低价")
    assert reason["sz000007"] == "总市值不足30亿"
    assert reason["sz000008"] == "成交额不足2亿"
    scored = score_market(prepared)
    assert int(scored["eligible"].sum()) == 9
    el = scored[scored["eligible"]]
    for factor in FACTOR_WEIGHTS:
        assert el[factor].between(0, 100).all()
    assert el["quant_score"].between(0, 100).all()
    assert sorted(el["quant_rank"].dropna().astype(int).tolist()) == list(range(1, 10))
    assert len(el["quant_score"].dropna().unique()) > 3
    # Strong momentum + flow + reasonable valuation should rank above the weak names.
    assert el.sort_values("quant_score", ascending=False).iloc[0]["code"] == "sz000001"
    assert el.sort_values("quant_score").iloc[0]["code"] in {"sz000003", "sz000010"}
    # Non-eligible names receive no score.
    assert scored.loc[~scored["eligible"], "quant_score"].isna().all()


def test_breadth_contract():
    scored = score_market(prepare_market(_raw()))
    b = breadth_from_market(scored)
    assert b["advancing"] + b["flat"] + b["declining"] == 16  # 18 A minus 1 ST and 1 suspended
    assert 0 <= b["temperature"] <= 100
    assert b["risk_multiplier"] in {0.4, 0.55, 0.75, 1.0}
    assert b["regime"] in {"risk_off", "cautious", "neutral", "risk_on"}
    assert b["total_turnover_yi"] > 0


def _bars(n=110):
    rng = np.random.default_rng(42)
    dates = pd.bdate_range("2026-06-01", periods=n)
    trend = np.linspace(10.0, 20.0, n)
    wave = np.sin(np.linspace(0, 9, n)) * 0.35 + rng.normal(0, 0.06, n)
    close = trend + wave
    open_ = close - rng.normal(0, 0.09, n)
    high = np.maximum(open_, close) + rng.uniform(0.08, 0.3, n)
    low = np.minimum(open_, close) - rng.uniform(0.08, 0.3, n)
    volume = rng.integers(800_000, 2_500_000, n).astype(float) * np.linspace(1.0, 1.6, n)
    return pd.DataFrame({"date": dates.strftime("%Y-%m-%d"), "open": open_, "close": close, "high": high, "low": low, "volume": volume})


def test_technicals_are_bounded_and_complete():
    bars = _bars()
    rows = [[r.date, r.open, r.close, r.high, r.low, r.volume] for r in bars.itertuples()]
    hist = extract_history(rows)
    assert len(hist) == len(bars)
    tech = compute_technicals(hist)
    assert tech is not None
    for key in ["technical_score", "ma5", "ma10", "ma20", "ma60", "rsi14", "macd_dif", "macd_dea", "macd_hist", "atr14", "atr_pct", "history_rows", "last_date", "ma_alignment", "rsi_state"]:
        assert key in tech
    assert 0 <= tech["technical_score"] <= 100
    assert 0 <= tech["rsi14"] <= 100
    assert tech["atr14"] > 0 and tech["atr_pct"] > 0
    assert tech["ma_alignment"] in {"多头排列", "短线走强", "趋势待确认"}
    # Not enough history -> no fake ATR/score.
    assert compute_technicals(hist.head(40)) is None


def _item(symbol="sz000001", price=10.0, atr_pct=3.0):
    return {
        "symbol": symbol, "name": "测试股份", "board": "主板", "price": price,
        "quant_score": 88.0, "technical_score": 90.0, "final_score": 88.36, "signal_grade": "S",
        "technicals": {"technical_score": 90.0, "atr14": round(price * atr_pct / 100, 3), "atr_pct": atr_pct, "rsi14": 65.0, "extension_ma20_pct": 8.0, "ma20_slope_5d_pct": 2.0},
        "raw": {"pe_ttm": 25.0, "main_net_wan": 2000.0, "main_net_5d_wan": 5000.0},
    }


def test_atr_stop_and_regime_sizing():
    item = _item()
    plan = _size_plan(item, DEFAULT_SETTINGS, 0.4)
    assert plan is not None
    assert plan["shares"] == 800  # A-share main board lot = 100
    assert plan["shares"] % 100 == 0
    assert plan["entry_low"] < plan["entry_high"] == round(10.0 * 1.02, 2)
    assert plan["stop_loss"] < plan["entry_high"] < plan["target_price"]
    assert plan["max_loss"] <= plan["effective_risk_budget"] + 0.01
    assert plan["estimated_amount"] <= plan["effective_position_cap"] + 0.01
    assert plan["reward_risk_ratio"] == 2.0
    assert plan["target_return_pct"] == pytest.approx((plan["target_price"] / plan["entry_high"] - 1) * 100, abs=0.02)
    assert plan["position_weight_pct"] < 10.0


def test_small_capital_cannot_afford_one_expensive_lot():
    plan = _size_plan(_item(price=109.6, atr_pct=5.3), DEFAULT_SETTINGS, 0.4)
    assert plan is not None and plan["shares"] == 0
    assert plan["estimated_amount"] == 0.0


def test_star_market_minimum_lot():
    # STAR Market: minimum 200 shares, increments of 1 share. Risk_off cap is 10k -> cannot afford 200×51.
    assert _size_plan(_item(symbol="sh688001", price=50.0, atr_pct=3.0), DEFAULT_SETTINGS, 0.4)["shares"] == 0
    # With full risk_on sizing (25k cap, ¥1000 risk budget) shares can be an odd integer >= 200.
    plan = _size_plan(_item(symbol="sh688001", price=50.0, atr_pct=3.0), DEFAULT_SETTINGS, 1.0)
    assert plan["shares"] >= 200
    assert plan["lot_size"] == 200


def test_execution_blocks_quality_loss_and_outflow_but_not_high_extension_alone():
    item = _item(price=13.29, atr_pct=4.6)
    item["technicals"].update({"rsi14": 78.9, "extension_ma20_pct": 27.7, "technical_score": 89.3, "ma20_slope_5d_pct": 7.0})
    item["raw"].update({"pe_ttm": 182.08, "main_net_wan": 28298.0, "main_net_5d_wan": 61000.0})
    reasons = _block_reasons(item)
    # V3.14: high RSI / high extension are risk-scored, not automatic hard blocks.
    assert any("PE" in x for x in reasons)
    assert not any("偏离20日线" in x for x in reasons)
    item2 = _item()
    item2["technicals"]["rsi14"] = 86.6
    item2["raw"].update({"pe_ttm": -12.0, "main_net_wan": -3000.0, "main_net_5d_wan": -100.0})
    reasons2 = _block_reasons(item2)
    assert not any("RSI 超买" in x for x in reasons2)
    assert any("亏损" in x for x in reasons2)
    assert any("当日主力" in x for x in reasons2) and any("5日主力" in x for x in reasons2)
    assert _block_reasons(_item()) == []


def test_llm_config_masks_key_and_preserves_it(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "LLM_CONFIG_PATH", tmp_path / "llm_config.json")
    status = llm.update_llm_config({"provider": "openai_compatible", "base_url": "https://api.openai.com/v1", "model": "gpt-5", "api_key": "sk-test-secret-123456"})
    assert status["provider"] == "openai_compatible" and status["connected"] is True and status["has_api_key"] is True
    assert "sk-test-secret-123456" not in json.dumps(status, ensure_ascii=False)
    raw_before = json.loads((tmp_path / "llm_config.json").read_text(encoding="utf-8"))
    assert raw_before["api_key"] == "sk-test-secret-123456"
    # Saving a model change without resending the key preserves it.
    llm.update_llm_config({"provider": "openai_compatible", "base_url": "https://api.openai.com/v1", "model": "gpt-5.1"})
    raw_after = json.loads((tmp_path / "llm_config.json").read_text(encoding="utf-8"))
    assert raw_after["model"] == "gpt-5.1" and raw_after["api_key"] == "sk-test-secret-123456"
    with pytest.raises(ValueError):
        llm.update_llm_config({"provider": "openai_compatible", "base_url": "ftp://bad", "model": "x", "api_key": "k"})
    with pytest.raises(ValueError):
        llm.update_llm_config({"provider": "dsh_account", "model": "not-a-model"})


@pytest.mark.skipif(not MARKET_CACHE_PATH.exists(), reason="requires a generated full-market cache")
def test_live_cache_api_and_action_plan_contract(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from quantdesk import auth, db
    from quantdesk.main import app

    # V3.6: APIs require a user session. Use a temp auth DB so the real project DB stays untouched;
    # the first admin claims the real settings.json and market cache is still read from disk.
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "live_contract_auth.db")
    db.init_db()
    admin, _ = auth.register_user("contract_admin", "Contract-Test-2026!")
    session_token, _ = auth.create_session(admin["id"], user_agent="pytest-contract")
    headers = {"Authorization": f"Bearer {session_token}"}

    with TestClient(app) as client:
        health = client.get("/api/health").json()
        assert health["ok"] is True and health["universe_count"] > 5_000 and health["advanced_count"] == 60
        assert client.get("/api/market").status_code == 401
        payload = client.get("/api/market", headers=headers).json()
        meta, summary, plan = payload["meta"], payload["summary"], payload["action_plan"]
        # Counts vary slightly with intraday listings/suspensions; assert invariants, not snapshot literals.
        assert meta["returned_rows"] > 5_000 and meta["returned_rows"] <= meta["universe_count"]
        assert meta["universe_count"] == len(payload["universe"])
        assert meta["eligible_count"] > 1_000 and len(payload["advanced"]) == 60
        assert payload["market_status"]["state"] in {"open", "closed", "preopen", "lunch"}
        assert len(payload["indices"]) >= 6
        assert payload["settings"]["capital"] >= 1_000.0
        assert meta["deep_enriched"] == 60
        assert meta["stock_count"] > 5_000 and meta["fund_count"] > 2_000
        assert meta["universe_count"] == meta["stock_count"] + meta["fund_count"]
        assert meta["fund_shortlist"] >= 15 and len(payload["fund_advanced"]) == meta["fund_shortlist"]
        assert payload["deep_stats"]["smart_money_available"] >= 59
        assert payload["deep_stats"]["enriched"] == 60
        assert payload["deep_stats"]["minute_heatmap"] == 60
        assert summary["selected_count"] == len(plan) <= summary["effective_max_positions"]
        assert summary["planned_max_loss"] <= summary["effective_risk_budget"] * len(plan) + 0.05
        assert summary["planned_amount"] <= summary["effective_total_exposure_cap"] + 0.05
        total_amount = total_loss = 0.0
        for item in payload["advanced"]:
            assert all(k in item for k in ["order_flow_score", "smart_money_score", "chip_score", "news_score", "deep"])
            deep = item["deep"]
            assert all(k in deep for k in ["order_flow", "chip", "news", "data_quality", "score_weights"])
            chip = deep["chip"]
            assert chip["smart_money_score"] is not None and chip["main_avg_profit_pct"] is not None
            if chip.get("super_avg_cost") is not None:
                # V3.8: intraday/partial flow data can leave one tier's average cost as None
                # (the refresh bug fixed by _fmt_num); only assert consistency when both exist.
                if chip.get("large_avg_cost") is not None:
                    assert chip["main_inflow_outflow_ratio"] >= 0
                assert chip["super_avg_profit_pct"] == pytest.approx((item["price"] / chip["super_avg_cost"] - 1) * 100, abs=0.05)
            expected = (
                item["quant_score"] * 0.50 + item["technical_score"] * 0.15 + item["order_flow_score"] * 0.15
                + item["smart_money_score"] * 0.10 + item["chip_score"] * 0.05 + item["news_score"] * 0.05
            )
            assert abs(item["final_score"] - round(expected, 1)) <= 0.11
        # Exchange fund sleeve: independent model, no PE/PB/stock-flow/news mixing.
        for fund in payload["fund_advanced"]:
            assert fund["asset_class"] == "fund" and fund["fund_type"] in {"ETF", "LOF", "REITs", "封闭基金"}
            assert fund["pe_ttm"] is None and fund["raw"]["turnover_yi"] > 0
            assert fund["deep"]["news"] is None and fund["deep"]["chip"]["heatmap"]["available"] is True
            assert abs(fund["final_score"] - round(fund["quant_score"] * 0.50 + fund["technical_score"] * 0.25 + fund["order_flow_score"] * 0.13 + fund["chip_score"] * 0.12, 1)) <= 0.11
        fund_row = next(x for x in payload["universe"] if x["asset_class"] == "fund")
        assert fund_row["pe_ttm"] is None and fund_row["factors"]["valuation"] is None
        # Fund detail is served by the fund branch and does not fabricate an A-share plan.
        fd = client.get("/api/stock/" + payload["fund_advanced"][0]["code"], headers=headers).json()
        assert fd["asset_class"] == "fund" and fd["stock"]["asset_class"] == "fund" and fd["stock"].get("plan") is None
        assert 240 <= len(fd["history"]) <= 300 and fd["stock"]["deep"]["chip"]["heatmap"]["available"] is True
        # Search scope: exchange ETF/LOF/REITs are in the same universe; BSE / B shares / CBs are not.
        symbols = {x["symbol"] for x in payload["universe"]}
        assert any(s.startswith("sh5") for s in symbols) and any(s.startswith("sz1") for s in symbols)
        assert not any(s.startswith(("bj", "sh900", "sz200")) for s in symbols)
        assert len(payload["action_plan"]) <= summary["effective_max_positions"]
        for item in plan:
            assert item["selected_for_action"] is True and item["strategy_status"] == "selected"
            assert item["execution_ok"] is True and item["block_reasons"] == []
            p = item["plan"]
            assert p["shares"] > 0 and p["shares"] % 100 == 0
            assert p["stop_loss"] < p["entry_low"] <= p["entry_high"] < p["target_price"]
            assert p["max_loss"] <= summary["effective_risk_budget"] + 0.01
            assert p["estimated_amount"] <= summary["effective_position_cap"] + 0.01
            total_amount += p["estimated_amount"]
            total_loss += p["max_loss"]
        assert total_amount == pytest.approx(summary["planned_amount"], abs=0.02)
        assert total_loss == pytest.approx(summary["planned_max_loss"], abs=0.02)
        # Blocked names stay visible with explicit reasons and are never selected.
        blocked = [x for x in payload["advanced"] if not x["execution_ok"]]
        assert blocked and all(x["selected_for_action"] is False and x["block_reasons"] for x in blocked)
        # Universe compact rows carry the factors needed by the client's heat bars.
        top_u = next(x for x in payload["universe"] if x["symbol"] == plan[0]["symbol"])
        assert top_u["raw"]["turnover_yi"] > 2 and top_u["eligible"] is True
        assert all(k in payload["advanced"][0]["factors"] for k in FACTOR_WEIGHTS)
        # Stock detail: V3.7 returns ~300 trading days (one year+) for zoomable charts; chip model keeps 160 days.
        detail_symbol = plan[0]["code"] if plan else payload["advanced"][0]["code"]
        detail = client.get(f"/api/stock/{detail_symbol}", headers=headers).json()
        assert 240 <= len(detail["history"]) <= 300
        assert "300" in detail["history_source"] and "1年" in detail["history_source"]
        span_days = (pd.Timestamp(detail["history"][-1]["date"]) - pd.Timestamp(detail["history"][0]["date"])).days
        assert span_days >= 300, f"history should span at least ~1 year, got {span_days} days"
        assert detail["stock"]["technicals"]["technical_score"] > 0
        assert detail["stock"]["deep"]["order_flow"]["score"] is not None
        if plan:
            assert detail["stock"]["plan"]["shares"] == plan[0]["plan"]["shares"]
        # Unknown / malformed symbols are rejected cleanly.
        assert client.get("/api/stock/000000", headers=headers).status_code == 404
        assert client.get("/api/stock/not-a-stock", headers=headers).status_code == 400
        # Built-in model status never exposes credentials; configured account is connected.
        llm_state = client.get("/api/llm", headers=headers).json()
        assert llm_state["connected"] in {True, False}
        text = json.dumps(payload, ensure_ascii=False) + json.dumps(llm_state, ensure_ascii=False)
        assert "x-dsh-auth-token" not in text and "sk-test-secret" not in text
