from __future__ import annotations

import json

import pytest

from quantdesk import config, high_board


def test_seed_heat_and_no_auto_order():
    state = high_board._state_from_seed()
    pub = high_board.public_status(state)
    assert pub["status"] == "paper_only"
    assert pub["auto_order"] is False
    assert pub["heat"]["k_step"] == 16 and pub["heat"]["is_hot"] is False
    assert pub["plans"] == []
    assert pub["next_session"] == "2027-01-04"
    assert pub["evidence"]["portfolio_10w"]["oos_net_pct"] == 82.71
    assert "不自动下单" in pub["disclaimer"]


def _state(history, rows, max_streak):
    return {
        "version": high_board.MODEL_VERSION,
        "history": history,
        "snapshot": {"date": history[-1]["date"], "max_streak": max_streak, "rows": rows},
    }


def test_w1_hot_plan_is_paper_and_w1_priority():
    history = [{"date": f"2026-10-{(i % 28) + 1:02d}", "n_lu": 0, "max_streak": 0} for i in range(60)]
    # Three latest high counts -> current lu_ma3 at the top of the 60-day window (k=60).
    history += [{"date": "2026-12-29", "n_lu": 10, "max_streak": 1},
                {"date": "2026-12-30", "n_lu": 10, "max_streak": 1},
                {"date": "2026-12-31", "n_lu": 10, "max_streak": 5}]
    rows = [
        {"symbol": "sh600001", "name": "高标A", "boards": 5, "amount_yi": 5.0},
        {"symbol": "sh600002", "name": "高标B", "boards": 3, "amount_yi": 2.0},
        {"symbol": "sh600003", "name": "ST高标", "boards": 4, "amount_yi": 9.0},
    ]
    state = _state(history, rows, 5)
    high_board._recompute(state)
    assert state["heat"]["k_step"] == 60 and state["heat"]["is_hot"] is True
    assert [p["symbol"] for p in state["plans"]] == ["sh600001", "sh600002"]
    assert all(p["source"] == "W1" for p in state["plans"])
    assert all(p["entry_rule"].startswith("T+1 开盘") and "T+2 收盘" in p["exit_rule"] for p in state["plans"])


def test_w2_new_leader_plan():
    history = [{"date": f"2026-10-{(i % 28) + 1:02d}", "n_lu": 0, "max_streak": 0} for i in range(60)]
    history += [{"date": "2026-12-29", "n_lu": 0, "max_streak": 6},
                {"date": "2026-12-30", "n_lu": 0, "max_streak": 6},
                {"date": "2026-12-31", "n_lu": 2, "max_streak": 2}]
    rows = [{"symbol": "sz000001", "name": "新龙头", "boards": 2, "amount_yi": 1.5}]
    state = _state(history, rows, 2)
    high_board._recompute(state)
    assert state["plans"][0]["source"] == "W2"
    assert state["plans"][0]["symbol"] == "sz000001"


def test_live_update_counts_frozen_universe_and_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    universe = [{"symbol": "sh600570", "name": "恒生电子", "board": "主板", "change_pct": 10.0}]
    # Include a non-whitelist limit-up: it must not affect the frozen universe count.
    universe.append({"symbol": "sz000999", "name": "外部票", "board": "主板", "change_pct": 10.0})
    st = {
        "meta": {"trade_date": "2026-12-31", "is_intraday": False, "market_state": "closed"},
        "limit_up": [{"symbol": "sh600570", "name": "恒生电子", "boards": 3, "amount_yi": 2.0}],
    }
    state = high_board.update_from_market(universe, st)
    assert state["snapshot"]["date"] == "2026-12-31"
    assert state["snapshot"]["rows"][0]["symbol"] == "sh600570"
    assert state["history"][-1]["n_lu"] == 1  # only the frozen 800-sample member
    first = json.loads((tmp_path / "high_board_state.json").read_text("utf-8"))
    assert first["signal_date"] == "2026-12-31"
    again = high_board.update_from_market(universe, st)
    assert again["snapshot"]["date"] == "2026-12-31"
    assert len(again["history"]) == len(first["history"])


def test_intraday_does_not_overwrite_closed_signal(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    st = {
        "meta": {"trade_date": "2026-12-31", "is_intraday": True, "market_state": "open"},
        "limit_up": [{"symbol": "sh600570", "name": "恒生电子", "boards": 5, "amount_yi": 2.0}],
    }
    state = high_board.update_from_market([], st)
    assert state["plans"] == []
    assert "盘中不更新" in state.get("intraday_note", "")


def test_paper_trade_lifecycle_entry_exit_and_cost(monkeypatch):
    state = {
        "paper_trades": [
            {
                "id": "2026-12-31:sh600001:W1",
                "symbol": "sh600001",
                "name": "高标A",
                "source": "W1",
                "signal_date": "2026-12-31",
                "entry_session": "2027-01-04",
                "exit_session": "2027-01-05",
                "status": "pending_entry",
            }
        ]
    }
    rows = [
        ["2026-12-31", 9.8, 10.0, 10.1, 9.7, 1000.0],
        ["2027-01-04", 10.2, 10.4, 10.5, 10.0, 1000.0],
        ["2027-01-05", 10.5, 11.0, 11.2, 10.4, 1000.0],
    ]
    monkeypatch.setattr(high_board, "_paper_kline", lambda symbol, force=True: rows)
    high_board.update_paper_trades(state, "2027-01-04")
    t = state["paper_trades"][0]
    assert t["status"] == "entered" and t["entry_open"] == 10.2 and t.get("exit_price") is None
    high_board.update_paper_trades(state, "2027-01-05")
    assert t["status"] == "closed" and t["exit_price"] == 11.0
    assert t["gross_pct"] == pytest.approx((11.0 / 10.2 - 1) * 100, abs=0.01)
    assert t["net_10w_pct"] == pytest.approx(t["gross_pct"] - 0.302, abs=0.01)
    assert t["net_1w_pct"] == pytest.approx(t["gross_pct"] - 0.752, abs=0.01)
    pub = high_board.paper_summary(state)
    assert pub["closed_n"] == 1 and pub["net_10w"]["n"] == 1 and pub["net_1w"]["n"] == 1


def test_paper_blocks_limit_up_open(monkeypatch):
    state = {
        "paper_trades": [
            {
                "id": "x", "symbol": "sh600001", "name": "高标A", "source": "W1",
                "signal_date": "2026-12-31", "entry_session": "2027-01-04", "exit_session": "2027-01-05",
                "status": "pending_entry",
            }
        ]
    }
    rows = [
        ["2026-12-31", 9.8, 10.0, 10.1, 9.7, 1000.0],
        ["2027-01-04", 11.0, 11.0, 11.0, 11.0, 1000.0],
    ]
    monkeypatch.setattr(high_board, "_paper_kline", lambda symbol, force=True: rows)
    high_board.update_paper_trades(state, "2027-01-04")
    t = state["paper_trades"][0]
    assert t["status"] == "blocked" and "limit_up" in t["blocked_reason"]
