"""V3.2 tests: 同花顺-style indicator features, next-open backtest, and shadow simulation accounting."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from quantdesk import db, indicators, simulation, strategy_lab


def _bars(n: int = 180, seed: int = 7, start: float = 10.0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2025-01-02", periods=n)
    close = start * np.cumprod(1 + rng.normal(0.0015, 0.018, n))
    open_ = close * (1 + rng.normal(0, 0.004, n))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.009, n)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.009, n)))
    volume = rng.uniform(2e5, 1.2e6, n)
    turnover = rng.uniform(0.8, 8.0, n)
    return pd.DataFrame({"date": dates.strftime("%Y-%m-%d"), "open": open_.round(3), "close": close.round(3), "high": high.round(3), "low": low.round(3), "volume": volume.round(0), "turnover_rate": turnover.round(2), "amount_wan": (volume * close / 1e4).round(2)})


def test_indicator_features_are_bounded_and_complete():
    raw = _bars(180)
    f = indicators.compute_features(raw)
    for col in ["ma5", "ma10", "ma20", "ma60", "rsi6", "rsi12", "rsi14", "kdj_k", "kdj_d", "kdj_j", "vr24", "roc12", "wr14", "profit_ratio", "chip_avg_cost"]:
        assert col in f.columns
    assert f["profit_ratio"].dropna().between(0, 100).all()
    assert f["rsi14"].dropna().between(0, 100.01).all()
    assert f["wr14"].dropna().between(-0.01, 100.01).all()
    assert f["vr24"].dropna().ge(0).all()
    assert f["kdj_j"].notna().sum() > 100
    assert f["profit_ratio"].notna().sum() > 100
    # chip profit at the global max close should be much higher than at the global min close
    hi_i = int(f["close"].idxmax())
    lo_i = int(f["close"].idxmin())
    assert f.loc[hi_i, "profit_ratio"] > f.loc[lo_i, "profit_ratio"]
    # standard catalog invariants
    ids = [s["id"] for s in strategy_lab.STRATEGIES]
    assert len(ids) == len(set(ids)) == 14  # V3.8: 9 同花顺示例 + 2 验证候选 + 3 短线研究候选（含追高/打板）
    assert sum(1 for s in strategy_lab.STRATEGIES if s["group"] == "user_example") == 9
    assert sum(1 for s in strategy_lab.STRATEGIES if s["group"] == "improved") == 2
    assert sum(1 for s in strategy_lab.STRATEGIES if s["group"] == "short_term") == 3
    assert sum(1 for s in strategy_lab.STRATEGIES if s.get("flow_required")) == 5  # 2 同花顺示例 + 3 短线候选
    for s in strategy_lab.public_catalog():
        assert s["ths_buy"] and s["ths_sell"]
        assert s["definition"] and s["display_rule"]


def test_backtest_next_open_execution_costs_and_no_lookahead():
    raw = _bars(150, seed=11)
    f = indicators.compute_features(raw)
    f["limit_pct"] = 0.10
    stocks = {"sz000001": {"meta": {"symbol": "sz000001", "code": "000001", "name": "测试股", "board": "主板"}, "df": f}}
    strategy = {
        "id": "unit", "name": "单元策略", "group": "improved", "buy_cn": "收盘>MA5", "sell_cn": "收盘<MA5",
        "buy": lambda x: (x["close"] > x["ma5"]).fillna(False), "sell": lambda x: (x["close"] < x["ma5"]).fillna(False),
        "stop_loss_pct": None, "trail_stop_pct": None,
    }
    start = str(f["date"].iloc[70])
    end = str(f["date"].iloc[-1])
    r = strategy_lab.run_backtest(strategy, stocks, start=start, end=end, initial_cash=100000)
    assert r["end"] == end and r["equity"][0]["date"] == r["equity"][0]["date"]
    buys = [t for t in r["trades"] if t["side"] == "buy"]
    sells = [t for t in r["trades"] if t["side"] == "sell"]
    assert len(buys) >= 3 and len(sells) >= 2
    p = r["params"]
    for t in buys[:5]:
        row = f.loc[f["date"] == t["trade_date"]].iloc[0]
        assert abs(t["price"] - float(row["open"]) * (1 + p["slippage"])) < 0.002
        assert t["shares"] % 100 == 0 and t["shares"] >= 100
        assert t["fee"] >= p["min_fee"] - 0.01
    for t in sells[:5]:
        row = f.loc[f["date"] == t["trade_date"]].iloc[0]
        assert abs(t["price"] - float(row["open"]) * (1 - p["slippage"])) < 0.002
        assert t["hold_days"] >= 1
        assert t["trade_date"] > t["entry_date"]
    # equity curve contains every trading day in the range and benchmark starts at 100000
    assert len(r["equity"]) >= 70
    assert r["equity"][0]["benchmark"] == 100000.0
    m = r["metrics"]
    assert m["trades_closed"] == len(sells)
    assert m["max_drawdown_pct"] <= 0
    assert r["equity"][-1]["equity"] == pytest.approx(100000 * (1 + m["total_return_pct"] / 100), rel=5e-4)


def test_shadow_simulation_next_open_replay_and_t_plus_one(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "sim_test.db")
    db.init_db()
    monkeypatch.setattr(simulation, "iso_now", lambda: "2026-12-27T13:00:00+08:00")
    # V3.8: create_account/run_account also consult now_cn() to decide whether a new account is created
    # intraday (<15:05 on a weekday skips the previous close signal). Freeze it to a weekend afternoon so the
    # test does not depend on the real wall clock (it used to fail when run on a Monday midday).
    monkeypatch.setattr(simulation, "now_cn", lambda: datetime(2026, 12, 27, 16, 0, 0, tzinfo=timezone(timedelta(hours=8))))
    # Synthetic strategy: buy signal on 2026-12-25 close, sell signal on 2026-12-28 close.
    test_strategy = {
        "id": "_test_sim", "name": "单元模拟策略", "group": "improved", "source": "test", "buy_cn": "测试买入信号", "sell_cn": "测试卖出信号",
        "display_rule": "", "definition": "", "thesis": "",
        "buy": lambda x: x["date"].astype(str) == "2026-12-25",
        "sell": lambda x: x["date"].astype(str) == "2026-12-28",
        "stop_loss_pct": None, "trail_stop_pct": None, "flow_required": False,
    }
    monkeypatch.setitem(simulation.STRATEGY_BY_ID, "_test_sim", test_strategy)

    def frame(rows):
        d = pd.DataFrame(rows)
        d["limit_pct"] = 0.10
        return {"sz000001": {"meta": {"symbol": "sz000001", "code": "000001", "name": "测试股", "board": "主板"}, "df": d}}

    fri = frame([
        {"date": "2026-12-24", "open": 9.8, "close": 9.9, "high": 9.95, "low": 9.75, "ret1": 1.0},
        {"date": "2026-12-25", "open": 9.9, "close": 10.0, "high": 10.05, "low": 9.88, "ret1": 1.0},
    ])
    monkeypatch.setattr(simulation, "_features_for_simulation", lambda: (fri, "2026-12-25"))
    st = simulation.create_account("_test_sim", "单元测试模拟盘", 100000.0)
    aid = st["account"]["id"]
    assert st["account"]["total_equity"] == 100000.0 and len(st["pending_orders"]) == 1
    order = st["pending_orders"][0]
    assert order["side"] == "buy" and order["signal_date"] == "2026-12-25" and order["status"] == "pending"

    # Monday 2026-12-28: buy fills at open + slippage; sell signal generated at close -> pending for Tuesday.
    mon = frame([
        {"date": "2026-12-24", "open": 9.8, "close": 9.9, "high": 9.95, "low": 9.75, "ret1": 1.0},
        {"date": "2026-12-25", "open": 9.9, "close": 10.0, "high": 10.05, "low": 9.88, "ret1": 1.0},
        {"date": "2026-12-28", "open": 10.0, "close": 10.5, "high": 10.6, "low": 9.95, "ret1": 5.0},
    ])
    monkeypatch.setattr(simulation, "_features_for_simulation", lambda: (mon, "2026-12-28"))
    st = simulation.run_account(aid)
    assert st["account"]["last_signal_date"] == "2026-12-28"
    assert len(st["positions"]) == 1 and len(st["trades"]) == 1
    pos = st["positions"][0]
    assert pos["shares"] == 1900  # ~20% of 100k / (10.00*1.0007), rounded down to 100-share lot
    assert pos["entry_price"] == pytest.approx(10.007, abs=0.002)
    assert st["trades"][0]["side"] == "buy" and st["trades"][0]["trade_date"] == "2026-12-28"
    assert len(st["pending_orders"]) == 1 and st["pending_orders"][0]["side"] == "sell"
    assert st["pending_orders"][0]["signal_date"] == "2026-12-28"
    assert st["account"]["cash"] == pytest.approx(100000 - 1900 * pos["entry_price"] - max(5.0, 1900 * pos["entry_price"] * 0.0003), abs=0.05)
    assert st["account"]["total_equity"] == pytest.approx(st["account"]["cash"] + 1900 * 10.5, abs=0.05)
    assert [e["date"] for e in st["equity"]] == ["2026-12-27", "2026-12-28"]
    # T+1: sell cannot happen on the same day as buy; it fills Tuesday open.
    tue = frame([
        {"date": "2026-12-24", "open": 9.8, "close": 9.9, "high": 9.95, "low": 9.75, "ret1": 1.0},
        {"date": "2026-12-25", "open": 9.9, "close": 10.0, "high": 10.05, "low": 9.88, "ret1": 1.0},
        {"date": "2026-12-28", "open": 10.0, "close": 10.5, "high": 10.6, "low": 9.95, "ret1": 5.0},
        {"date": "2026-12-29", "open": 10.4, "close": 10.3, "high": 10.5, "low": 10.2, "ret1": -1.9},
    ])
    monkeypatch.setattr(simulation, "_features_for_simulation", lambda: (tue, "2026-12-29"))
    st = simulation.run_account(aid)
    assert st["positions"] == [] and len(st["trades"]) == 2
    sell = st["trades"][1]
    assert sell["side"] == "sell" and sell["trade_date"] == "2026-12-29" and sell["entry_date"] == "2026-12-28"
    assert sell["price"] == pytest.approx(10.4 * (1 - 0.0007), abs=0.002)
    assert sell["pnl"] > 600 and sell["hold_days"] == 1
    assert st["account"]["total_equity"] == pytest.approx(st["account"]["cash"], abs=0.05)
    assert len(st["equity"]) == 3 and st["equity"][-1]["date"] == "2026-12-29"
    # Running again with no new session must be idempotent (no duplicate trades/equity).
    st2 = simulation.run_account(aid)
    assert len(st2["trades"]) == 2 and len(st2["equity"]) == 3
    assert len(simulation.list_accounts()) == 1
    assert db.verify_audit_chain()["ok"] is True
