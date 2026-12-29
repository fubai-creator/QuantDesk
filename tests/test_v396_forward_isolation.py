"""V3.9.6 multi-user forward-record isolation: signals carry user/settings and never overwrite."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from quantdesk import db, signal_review
from quantdesk import main as main_module
from quantdesk.service import QuantService

CN = timezone(timedelta(hours=8))


def _payload(snapshot_at: str, symbol: str, name: str, plan: dict) -> dict:
    return {
        "meta": {"fetched_at": snapshot_at},
        "advanced": [{
            "symbol": symbol, "name": name, "final_rank": 1, "quant_score": 80.0, "technical_score": 80.0,
            "order_flow_score": 80.0, "chip_score": 80.0, "news_score": 80.0, "final_score": 84.0,
            "execution_ok": True, "selected_for_action": True, "factors": {"momentum": 80.0},
            "deep": {}, "block_reasons": [],
        }],
        "action_plan": [{"symbol": symbol, "name": name, "final_score": 84.0, "plan": plan}],
    }


def _fake_kline(sessions, bars):
    def fake(symbol, *, days=520, force=False, **kwargs):
        if symbol == "sh000300":
            return [[d, "100", "100", "100", "100", "1000"] for d in sessions]
        return bars.get(symbol, [])
    return fake


def test_two_users_do_not_overwrite_signals_and_review_is_scoped(tmp_path, monkeypatch):
    db_path = tmp_path / "multi.db"
    monkeypatch.setattr(db, "DB_PATH", db_path)
    monkeypatch.setattr(signal_review.config, "DATA_DIR", tmp_path)
    db.init_db()
    svc = object.__new__(QuantService)
    snap = "2026-12-28T13:00:00+08:00"
    p_a = _payload(snap, "sh603383", "顶点软件", {"entry_low": 29.49, "entry_high": 30.54, "reference_price": 29.94, "max_chase_pct": 2.0})
    p_b = _payload(snap, "sz000088", "盐田港", {"entry_low": 5.16, "entry_high": 5.33, "reference_price": 5.23, "max_chase_pct": 2.0})

    svc._maybe_persist_research(p_a, user_id="user_10k", settings={"capital": 10000, "max_positions": 3, "risk_per_trade_pct": 3.0})
    svc._maybe_persist_research(p_a, user_id="user_10k", settings={"capital": 10000, "max_positions": 3, "risk_per_trade_pct": 3.0})  # idempotent
    svc._maybe_persist_research(p_b, user_id="user_100k", settings={"capital": 100000, "max_positions": 4, "risk_per_trade_pct": 1.0})

    with db.read_conn() as conn:
        factors = [dict(r) for r in conn.execute("SELECT * FROM factor_snapshots").fetchall()]
        sigs = [dict(r) for r in conn.execute("SELECT * FROM signals ORDER BY created_at,id").fetchall()]
    assert len(factors) == 1 and factors[0]["selected"] == 0
    assert len(sigs) == 2, "idempotent writes plus two distinct users should yield exactly two rows"
    metas = {json.loads(s["plan_json"])["_meta"]["user_id"]: json.loads(s["plan_json"])["_meta"] for s in sigs}
    assert set(metas) == {"user_10k", "user_100k"}
    assert metas["user_10k"]["settings"]["capital"] == 10000
    assert metas["user_100k"]["settings"]["capital"] == 100000
    assert metas["user_10k"]["settings_hash"] != metas["user_100k"]["settings_hash"]
    assert {s["symbol"] for s in sigs} == {"sh603383", "sz000088"}

    # The forward review uses each user's own rows, not the other account's list.
    sessions = ["2026-12-25", "2026-12-28", "2026-12-29"]
    bars = {
        "sh603383": [["2026-12-25", "29.8", "29.94", "30", "29.5", "1000"], ["2026-12-28", "30", "28.4", "30", "28.2", "1000"], ["2026-12-29", "28.4", "28.61", "28.7", "28.3", "1000"]],
        "sz000088": [["2026-12-25", "5.2", "5.23", "5.25", "5.15", "1000"], ["2026-12-28", "5.22", "5.41", "5.45", "5.2", "1000"], ["2026-12-29", "5.42", "5.45", "5.5", "5.4", "1000"]],
    }
    monkeypatch.setattr(signal_review, "get_kline", _fake_kline(sessions, bars))
    monkeypatch.setattr(signal_review, "now_cn", lambda: datetime(2026, 12, 29, 19, 0, tzinfo=CN))

    a = signal_review.build_signal_review(user_id="user_10k", _skip_high_score=True)
    b = signal_review.build_signal_review(user_id="user_100k", _skip_high_score=True)
    assert a["scope"] == "user" and a["coverage"]["signal_rows"] == 1 and a["rows"][0]["symbol"] == "sh603383"
    assert b["scope"] == "user" and b["coverage"]["signal_rows"] == 1 and b["rows"][0]["symbol"] == "sz000088"
    assert a["summary"]["t1"]["avg_pct"] == pytest.approx(0.74, abs=0.02)
    assert b["summary"]["t1"]["avg_pct"] == pytest.approx(0.55, abs=0.02)
    assert "legacy" not in a  # no old mixed rows in this fresh DB
    # No cross-account plan leakage in the persisted metadata.
    assert json.loads([s for s in sigs if s["symbol"] == "sh603383"][0]["plan_json"])["_meta"]["user_id"] == "user_10k"


def test_auto_forward_worker_due_uses_completed_session_not_last_run_at():
    # Before 15:05 the target is the previous trading day; at/after 15:05 it is today.
    assert main_module._auto_sim_target_date(datetime(2026, 12, 29, 14, 36, tzinfo=CN)) == "2026-12-28"
    assert main_module._auto_sim_target_date(datetime(2026, 12, 29, 15, 5, tzinfo=CN)) == "2026-12-29"
    assert main_module._auto_sim_target_date(datetime(2026, 12, 27, 10, 0, tzinfo=CN)) == "2026-12-25"  # Sunday -> Friday

    rows = [
        # Same-day pre-close run bumped last_run_at, but the completed session is still yesterday:
        # this account MUST be due after today's close (the old last_run_at check would skip it).
        {"account": {"id": "a", "status": "active", "last_run_at": "2026-12-29T14:36:00+08:00", "last_signal_date": "2026-12-28"}},
        {"account": {"id": "b", "status": "active", "last_run_at": "2026-12-29T15:20:00+08:00", "last_signal_date": "2026-12-29"}},
        {"account": {"id": "c", "status": "stopped", "last_run_at": "2026-12-27T15:00:00+08:00", "last_signal_date": "2026-12-25"}},
        {"account": {"id": "d", "status": "active", "last_run_at": "2026-12-29T15:21:00+08:00", "last_signal_date": "", "last_equity_date": "2026-12-28"}},
    ]
    due = main_module._sim_due_accounts(rows, "2026-12-29")
    assert [a["id"] for a in due] == ["a", "d"]
