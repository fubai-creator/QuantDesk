"""V3.10 data quality: keep Sina close/change/percentage fields when caching flow."""
from __future__ import annotations

import pytest
import pandas as pd

from quantdesk.deep import _sina_flow_tuple, compute_order_flow_raw


def test_sina_flow_tuple_populates_close_change_and_pcts():
    raw = {
        "opendate": "2026-12-31",
        "trade": "12.1500",
        "changeratio": "-0.0137987",
        "turnover": "72.0588",
        "netamount": "-123035076.0800",
        "ratioamount": "-0.0722759",
        "r0": "976530700.7500",
        "r1": "517477572.7000",
        "r2": "177604847.0700",
        "r3": "30718568.5000",
        "r0_net": "-206182193.7500",
        "r1_net": "39502421.6000",
        "r2_net": "34839990.5700",
        "r3_net": "8804705.5000",
    }
    row = _sina_flow_tuple("sz000001", raw)
    assert row is not None
    (
        symbol, d, close, change_pct, main_net, main_pct,
        super_net, super_pct, large_net, large_pct,
        medium_net, medium_pct, small_net, small_pct,
    ) = row
    assert symbol == "sz000001" and d == "2026-12-31"
    assert close == 12.15
    assert change_pct == -1.3799
    # Raw yuan converted to 万元; main = super + large.
    assert main_net == pytest.approx(-16667.977215, abs=1e-6)
    assert super_net == pytest.approx(-20618.219375, abs=1e-6)
    assert large_net == pytest.approx(3950.24216, abs=1e-6)
    # turnover = |netamount / ratioamount| ≈ 17.02亿元; percentages are fractions of it.
    assert main_pct is not None and -9.9 < main_pct < -9.6
    assert super_pct is not None and -12.2 < super_pct < -12.0
    assert large_pct is not None and 2.25 < large_pct < 2.4
    assert medium_pct is not None and 2.0 < medium_pct < 2.1
    assert small_pct is not None and 0.45 < small_pct < 0.6


def test_sina_flow_tuple_missing_fields_stay_null():
    row = _sina_flow_tuple("sh600000", {"opendate": "2026-12-31", "r0_net": "100", "r1_net": "-20"})
    assert row is not None
    assert row[2] is None and row[3] is None
    assert row[4] == 0.008  # 80 yuan -> 0.008 万元
    assert row[5] is None and row[7] is None
    assert _sina_flow_tuple("sh600000", {"opendate": ""}) is None


def test_order_flow_marks_lagged_sina_history_as_stale():
    history = pd.DataFrame({
        "date": ["2026-12-29", "2026-12-30"],
        "close": [10.0, 10.5],
        "amount_wan": [50000.0, 60000.0],
    })
    flows = [
        {"trade_date": "2026-12-29", "super_large_net": 1000.0, "large_net": 500.0, "medium_net": -400.0, "small_net": -1100.0},
        {"trade_date": "2026-12-30", "super_large_net": 2000.0, "large_net": 300.0, "medium_net": -900.0, "small_net": -1400.0},
    ]
    quote = {"quote_time": "20261231150000", "active_buy_ratio": 0.55, "queue_imbalance": 0.1}
    raw = {"main_net_wan": 1234.0, "main_net_5d_wan": 5000.0, "main_net_rate_pct": 2.0, "main_net_5d_rate_pct": 3.0}
    out = compute_order_flow_raw({"raw": raw}, quote, flows, history)
    # The four-tier history ends at 12-30 while the quote is from 12-31.
    assert out["multi_tier_available"] is True
    assert out["flow_date"] == "2026-12-30"
    assert out["flow_info_date"] == "2026-12-31"
    assert out["flow_lag_sessions"] == 1
    assert out["flow_is_stale"] is True
    # Same-day history is not flagged stale.
    fresh_hist = pd.DataFrame({
        "date": ["2026-12-30", "2026-12-31"],
        "close": [10.5, 11.0],
        "amount_wan": [60000.0, 70000.0],
    })
    fresh_flows = flows + [{"trade_date": "2026-12-31", "super_large_net": 500.0, "large_net": 100.0, "medium_net": -200.0, "small_net": -400.0}]
    out2 = compute_order_flow_raw({"raw": raw}, quote, fresh_flows, fresh_hist)
    assert out2["flow_date"] == "2026-12-31" and out2["flow_info_date"] == "2026-12-31"
    assert out2["flow_lag_sessions"] == 0 and out2["flow_is_stale"] is False
