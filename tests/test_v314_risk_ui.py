from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd

from quantdesk import deep as deep_engine
from quantdesk import limitup_watch
from quantdesk.market import is_trading_time, market_status
from quantdesk.service import (
    QuantService,
    _chip_overhang_risk,
    _market_stale,
    clean_settings,
)

SHANGHAI = timezone(timedelta(hours=8))


def _adv(name: str, symbol: str, final: float, chip: dict, *, change_pct: float, ext: float, rsi: float,
         ret5: float, ret20: float) -> dict:
    return {
        "symbol": symbol, "code": symbol[-6:], "name": name, "board": "主板",
        "price": 20.0 if name == "高位高获利" else 10.0,
        "change_pct": change_pct, "final_score": final, "action_score": final,
        "quant_score": final, "technical_score": 85.0, "execution_ok": True,
        "block_reasons": [], "selected_for_action": False, "strategy_status": "watch",
        "strategy_reasons": [], "factors": {},
        "technicals": {
            "technical_score": 85.0, "rsi14": rsi, "extension_ma20_pct": ext,
            "ma20_slope_5d_pct": 2.0, "atr14": 0.8, "atr_pct": 4.0,
        },
        "raw": {
            "zdf_d5": ret5, "zdf_d20": ret20, "pe_ttm": 30.0,
            "main_net_wan": 1000.0, "main_net_5d_wan": 2000.0,
        },
        "deep": {"chip": chip},
        "risk_flags": ["old-v313"], "overheat_penalty": 0.0,
    }


def test_holiday_market_status_and_staleness_are_calendar_aware():
    holiday = datetime(2027, 1, 1, 10, 0, tzinfo=SHANGHAI)
    assert market_status(holiday)["state"] == "closed"
    assert market_status(holiday)["label"] == "休市"
    meta = {"fetched_at": datetime(2026, 12, 31, 15, 9, 48, tzinfo=SHANGHAI).isoformat()}
    assert _market_stale(meta, holiday) is False
    # Background pollers and the forward-review worker must also respect the holiday,
    # not only the displayed market status.
    assert is_trading_time(holiday) is False
    assert is_trading_time(datetime(2027, 1, 1, 14, 0, tzinfo=SHANGHAI)) is False
    # A normal Thursday morning still opens.
    assert market_status(datetime(2026, 12, 31, 10, 0, tzinfo=SHANGHAI))["state"] == "open"
    assert is_trading_time(datetime(2026, 12, 31, 10, 0, tzinfo=SHANGHAI)) is True

    from quantdesk.main import _auto_sim_target_date

    # On a holiday (also after the nominal 15:05 cutoff), the forward record targets the
    # last completed trading session, never the holiday date itself.
    assert _auto_sim_target_date(holiday) == "2026-12-31"
    assert _auto_sim_target_date(datetime(2027, 1, 1, 16, 0, tzinfo=SHANGHAI)) == "2026-12-31"
    assert _auto_sim_target_date(datetime(2026, 12, 31, 14, 0, tzinfo=SHANGHAI)) == "2026-12-30"


def test_deep_chip_output_adds_position_and_bottom_share():
    rows = []
    for i in range(120):
        close = 10.0 + i * 0.08
        rows.append({
            "date": f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}",
            "open": close - 0.05, "high": close + 0.15, "low": close - 0.15, "close": close,
            "volume": 100000 + i * 100, "turnover_rate": 2.0, "amount_wan": 5000.0,
        })
    out = deep_engine.compute_chip_and_cost(pd.DataFrame(rows), [], rows[-1]["close"])
    assert out["available"] is True
    assert 0.0 <= out["bottom_chip_pct"] <= 100.0
    assert out["price_position_pct"] > 90.0
    assert out["bottom_chip_rule"] and out["price_position_rule"]


def test_chip_structure_falls_back_to_distribution_for_cached_items():
    chip = {
        "available": True, "profit_ratio_pct": 95.0, "main_cost_premium_pct": 30.0,
        "concentration90_width_pct": 45.0,
        "distribution": [{"price": 10.0, "weight_pct": 50.0}, {"price": 20.0, "weight_pct": 50.0}],
    }
    item = {
        "price": 19.0, "change_pct": 5.0,
        "technicals": {"extension_ma20_pct": 20.0, "rsi14": 75.0},
        "raw": {"zdf_d5": 10.0, "zdf_d20": 30.0},
        "deep": {"chip": chip},
    }
    cr = _chip_overhang_risk(item)
    assert cr["available"] is True
    assert chip["bottom_chip_pct"] == 50.0
    assert chip["price_position_pct"] == 90.0
    assert cr["metrics"]["bottom_chip_pct"] == 50.0
    assert cr["metrics"]["price_position_pct"] == 90.0
    assert cr["level"] in {"low", "moderate", "high"}


def test_legacy_cache_payload_reevaluates_risk_and_rank_immediately():
    cache = {
        "schema": 4, "version": "3.13.0",
        "meta": {
            "source": "test", "updated_at": "2027-01-01T10:00:00+08:00",
            "fetched_at": "2026-12-31T15:09:48+08:00", "next_session": "2027-01-04",
            "stock_count": 2, "fund_count": 0, "universe_count": 2, "eligible_count": 2,
            "technical_shortlist": 2, "fund_shortlist": 0, "universe_omitted": False,
        },
        "breadth": {
            "risk_multiplier": 1.0, "regime_label": "测试", "temperature": 55.0,
            "advancing": 1000, "flat": 100, "declining": 1000, "advance_ratio": 50.0,
            "median_change_pct": 0.0, "limit_up": 10, "limit_down": 5,
            "total_turnover_yi": 5000.0,
        },
        "indices": [],
        "short_term": {
            "meta": {"model": "stub", "trade_date": "2026-12-31",
                     "generated_at": "2026-12-31T15:09:48+08:00"},
            "limit_up": [], "momentum": [],
        },
        "high_board": {
            "version": "test", "plans": [], "heat": {}, "paper": {}, "evidence": {}, "auto_order": False,
        },
        "limitup_watch": limitup_watch.public_snapshot([], {}),
        "fund_advanced": [], "fund_model": {}, "universe": [],
        "advanced": [
            _adv(
                "高位高获利", "sh600001", 80.0,
                {"available": True, "profit_ratio_pct": 96.0, "main_cost_premium_pct": 34.0,
                 "concentration90_width_pct": 58.0, "bottom_chip_pct": 10.0, "price_position_pct": 98.0},
                change_pct=9.6, ext=36.0, rsi=83.0, ret5=28.0, ret20=85.0,
            ),
            _adv(
                "低位锁仓", "sz000002", 79.0,
                {"available": True, "profit_ratio_pct": 88.0, "main_cost_premium_pct": 12.0,
                 "concentration90_width_pct": 20.0, "bottom_chip_pct": 55.0, "price_position_pct": 38.0},
                change_pct=2.0, ext=4.0, rsi=58.0, ret5=5.0, ret20=8.0,
            ),
        ],
    }
    svc = QuantService()
    svc.cache = cache
    settings = clean_settings({
        "capital": 100000.0, "max_position_pct": 25.0, "max_exposure_pct": 100.0, "max_positions": 4,
        "risk_per_trade_pct": 1.0, "reward_risk_ratio": 2.0, "min_score": 68.0,
    })
    payload = svc.build_market_payload(settings, include_universe=False)
    by_name = {x["name"]: x for x in payload["advanced"]}
    assert [x["name"] for x in payload["advanced"]] == ["低位锁仓", "高位高获利"]
    low, high = by_name["低位锁仓"], by_name["高位高获利"]
    assert low["action_score"] == 79.0 and low["risk_level"] == "normal"
    assert low["chip_risk"]["context"] == "low_locked_high_profit"
    assert high["overheat_penalty"] == 3.0 and high["action_score"] == 77.0
    assert high["risk_level"] == "high" and high["position_multiplier"] == 0.5
    assert high["chip_risk"]["level"] == "high"
    assert payload["strategy"]["risk_model_version"] == "v314-chip-context"
    assert payload["action_plan"]  # both can still be planned; high risk gets a half-position hint
    assert payload["summary"]["effective_total_exposure_cap"] == 100000.0


def test_concentration_is_user_choice_not_hardcoded_ban():
    settings = clean_settings({
        "capital": 100000.0, "max_position_pct": 100.0, "max_exposure_pct": 100.0, "max_positions": 1,
        "risk_per_trade_pct": 5.0, "reward_risk_ratio": 2.0, "min_score": 68.0,
    })
    assert settings["max_position_pct"] == 100.0
    assert settings["max_exposure_pct"] == 100.0
    assert settings["max_positions"] == 1
