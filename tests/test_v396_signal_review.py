"""V3.9.6 signal review: entry-session mapping, dedupe, chase discipline and honest stats."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from quantdesk import db, signal_review

CN = timezone(timedelta(hours=8))


def test_entry_session_mapping_weekend_preopen_and_after_close():
    sessions = ["2026-12-25", "2026-12-28", "2026-12-29"]
    # Weekend / after-close -> next session; pre-open -> same session.
    assert signal_review.entry_session_for("2026-12-26T18:07:52+08:00", sessions) == "2026-12-28"
    assert signal_review.entry_session_for("2026-12-27T22:38:18+08:00", sessions) == "2026-12-28"
    assert signal_review.entry_session_for("2026-12-28T09:00:00+08:00", sessions) == "2026-12-28"
    assert signal_review.entry_session_for("2026-12-28T13:00:07+08:00", sessions) == "2026-12-29"
    assert signal_review.entry_session_for("2026-12-29T15:00:09+08:00", sessions) == "2026-12-30"
    # No calendar entry yet: still infer a pending next weekday instead of dropping it.
    assert signal_review.entry_session_for("2027-01-02T10:00:00+08:00", sessions) == "2027-01-04"


def _fake_kline(rows_by_symbol):
    def fake(symbol, *, days=520, force=False, **kwargs):
        return rows_by_symbol(symbol)
    return fake


def _row(date, open_, close, high=None, low=None, volume=1000.0):
    return [date, str(open_), str(close), str(high or max(open_, close)), str(low or min(open_, close)), str(volume)]


@pytest.fixture()
def review_db(tmp_path, monkeypatch):
    path = tmp_path / "review.db"
    monkeypatch.setattr(db, "DB_PATH", path)
    monkeypatch.setattr(signal_review.config, "DATA_DIR", tmp_path)
    db.init_db()
    return path


def _insert_signal(created_at, symbol, name, score, plan, *, action="trial_candidate", sid=None, info_at=None, meta=None):
    plan_out = dict(plan or {})
    if meta:
        plan_out["_meta"] = meta
    with db.write_conn() as conn:
        conn.execute(
            "INSERT INTO signals(id,created_at,market_fetched_at,symbol,name,action,final_score,plan_json,status) VALUES (?,?,?,?,?,?,?,?,?)",
            (sid or f"sig_{symbol}_{created_at[11:16]}", created_at, info_at or created_at, symbol, name, action, score, json.dumps(plan_out), "active"),
        )


def test_build_signal_review_dedupes_gap_guard_and_two_day(review_db, monkeypatch):
    sessions = ["2026-12-24", "2026-12-25", "2026-12-28", "2026-12-29"]
    index_rows = [_row(d, 100, 100) for d in sessions]
    bars = {
        "sz000088": [_row("2026-12-25", 5.2, 5.23), _row("2026-12-28", 5.22, 5.41), _row("2026-12-29", 5.42, 5.45)],
        "sh603383": [_row("2026-12-25", 29.8, 29.94), _row("2026-12-28", 30.0, 28.4), _row("2026-12-29", 28.4, 28.61)],
        "sh600626": [_row("2026-12-28", 4.4, 4.37), _row("2026-12-29", 4.33, 4.52)],
        "sz000001": [_row("2026-12-28", 10.0, 10.0), _row("2026-12-29", 10.6, 10.7)],
        "sz300231": [_row("2026-12-29", 8.3, 8.37)],
    }
    monkeypatch.setattr(signal_review, "get_kline", _fake_kline(lambda s: index_rows if s == "sh000300" else bars.get(s, [])))
    monkeypatch.setattr(signal_review, "now_cn", lambda: datetime(2026, 12, 29, 19, 0, tzinfo=CN))

    plan = {"entry_low": 5.16, "entry_high": 5.33, "reference_price": 5.23, "max_chase_pct": 2.0}
    _insert_signal("2026-12-26T18:07:52+08:00", "sz000088", "盐田港", 84.4, plan)
    _insert_signal("2026-12-27T22:38:18+08:00", "sz000088", "盐田港", 84.3, plan)  # duplicate entry+symbol, later wins
    _insert_signal("2026-12-27T22:38:18+08:00", "sh603383", "顶点软件", 85.6, {"entry_low": 29.49, "entry_high": 30.54, "reference_price": 29.94})
    _insert_signal("2026-12-28T13:00:07+08:00", "sh600626", "申达股份", 79.8, {"entry_low": 4.29, "entry_high": 4.45, "reference_price": 4.36})
    # Opens +6% -> excluded from the disciplined headline sample, still visible in detail.
    _insert_signal("2026-12-28T13:00:00+08:00", "sz000001", "平安银行", 78.0, {"entry_low": 9.8, "entry_high": 10.2, "reference_price": 10.0})
    # Signal on 12-29 -> next session 12-30 is pending.
    _insert_signal("2026-12-29T14:00:00+08:00", "sz300231", "银信科技", 78.2, {"entry_low": 8.24, "entry_high": 8.54, "reference_price": 8.37})
    # Non-trial actions must be ignored.
    _insert_signal("2026-12-28T10:00:00+08:00", "sh600000", "浦发银行", 60.0, {}, action="watch")

    r = signal_review.build_signal_review()
    assert r["available"] is True
    assert r["as_of"] == "2026-12-29"
    cov = r["coverage"]
    assert cov["signal_rows"] == 6
    assert cov["unique_events"] == 5  # 盐田港 twice -> once
    assert cov["evaluated_t1"] == 3  # 盐田港, 顶点软件, 申达股份 (gap>5% excluded)
    assert cov["evaluated_t2"] == 2  # 12-28 entries have 12-29 close
    assert cov["pending"] == 1
    assert cov["gap_skipped"] == 1
    assert cov["first_signal_at"].startswith("2026-12-26")

    t1 = r["summary"]["t1"]
    # (3.64 + -5.33 + 4.39) / 3 = +0.90; 2 of 3 winners.
    assert t1["n"] == 3 and t1["avg_pct"] == pytest.approx(0.9, abs=0.01)
    assert t1["win_rate_pct"] == pytest.approx(66.7, abs=0.1)
    assert t1["worst_pct"] == pytest.approx(-5.33, abs=0.01)
    # 2-day: 盐田港 +4.41%, 顶点软件 -4.63% -> -0.11%.
    t2 = r["summary"]["t2"]
    assert t2["n"] == 2 and t2["avg_pct"] == pytest.approx(-0.11, abs=0.01)
    assert r["summary"]["tone"] == "insufficient_sample"
    assert r["summary"]["sufficient_for_conclusion"] is False
    assert "不足以判断" in r["summary"]["verdict"]

    # Gap >5% row is kept in detail, flagged and excluded from disciplined stats.
    all_row = next(x for x in r["rows"] if x["symbol"] == "sz000001")
    assert all_row["status"] == "done" and all_row["gap_too_high"] is True and all_row["disciplined"] is False
    assert all_row["t1_pct"] == pytest.approx(0.94, abs=0.02)
    # Duplicate keeps the latest signal (12-27 22:38) and counts once.
    salt = [x for x in r["rows"] if x["symbol"] == "sz000088"]
    assert len(salt) == 1 and salt[0]["signal_at"].startswith("2026-12-27T22:38")

    # All three disciplined entries opened inside their saved plan range.
    assert r["summary"]["t1_within_plan_range"]["n"] == 3
    pending = [x for x in r["rows"] if x["entry_date"] == "2026-12-30"]
    assert len(pending) == 1 and pending[0]["status"] == "pending"


def test_signal_review_handles_empty_signals(review_db, monkeypatch):
    monkeypatch.setattr(signal_review, "get_kline", _fake_kline(lambda s: []))
    r = signal_review.build_signal_review()
    assert r["available"] is False
    assert "尚无系统试错候选信号" in r["reason"]


def test_preopen_signal_uses_market_time_not_late_write_time(review_db, monkeypatch):
    sessions = ["2026-12-25", "2026-12-28", "2026-12-29"]
    index_rows = [_row(d, 100, 100) for d in sessions]
    bars = {"sz000088": [_row("2026-12-25", 5.2, 5.23), _row("2026-12-28", 5.22, 5.41), _row("2026-12-29", 5.42, 5.45)]}
    monkeypatch.setattr(signal_review, "get_kline", _fake_kline(lambda s: index_rows if s == "sh000300" else bars.get(s, [])))
    monkeypatch.setattr(signal_review, "now_cn", lambda: datetime(2026, 12, 29, 19, 0, tzinfo=CN))
    # Snapshot/information time 09:25 (pre-open on 12-28) but the DB write landed at 09:35.
    _insert_signal("2026-12-28T09:35:00+08:00", "sz000088", "盐田港", 84.4,
                   {"entry_low": 5.16, "entry_high": 5.33, "reference_price": 5.23}, info_at="2026-12-28T09:25:00+08:00")
    r = signal_review.build_signal_review()
    assert r["coverage"]["evaluated_t1"] == 1
    row = r["rows"][0]
    assert row["entry_date"] == "2026-12-28"
    assert row["signal_at"] == "2026-12-28T09:25:00+08:00"
    assert row["t1_pct"] == pytest.approx(3.64, abs=0.02)


def test_high_score_review_uses_last_daily_snapshot_and_top5(review_db, monkeypatch):
    sessions = ["2026-12-25", "2026-12-28", "2026-12-29"]
    index_rows = [_row(d, 100, 100) for d in sessions]
    symbols = [f"sz00000{i}" for i in range(1, 7)]
    scores = [90.0, 80.0, 70.0, 60.0, 50.0, 40.0]
    # Day 1 (entry 12-28): score order matches return order (+4% ... -1%).
    # Day 2 (entry 12-29): return order is reversed (-1% ... +4%).
    ret_day1 = [0.04, 0.03, 0.02, 0.01, 0.0, -0.01]
    ret_day2 = [-0.01, 0.0, 0.01, 0.02, 0.03, 0.04]
    bars = {}
    for i, sym in enumerate(symbols):
        bars[sym] = [
            _row("2026-12-25", 10.0, 10.0),
            _row("2026-12-28", 10.0, 10.0 * (1 + ret_day1[i])),
            _row("2026-12-29", 10.0, 10.0 * (1 + ret_day2[i])),
        ]
    monkeypatch.setattr(signal_review, "get_kline", _fake_kline(lambda s: index_rows if s == "sh000300" else bars.get(s, [])))
    monkeypatch.setattr(signal_review, "now_cn", lambda: datetime(2026, 12, 29, 19, 0, tzinfo=CN))

    def add_snap(ts, sym, rank, score):
        with db.write_conn() as conn:
            conn.execute(
                "INSERT INTO factor_snapshots(snapshot_at,symbol,final_rank,name,quant_score,technical_score,order_flow_score,chip_score,news_score,final_score,execution_ok,selected,factors_json,deep_json,block_reasons_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (ts, sym, rank, sym, 50.0, 50.0, 50.0, 50.0, 50.0, score, 1, 1, "{}", "{}", "[]"),
            )
    # An earlier intraday snapshot must not be pooled into the top-60 pool.
    add_snap("2026-12-28T13:00:00+08:00", "sh600000", 1, 99.0)
    for rank, (sym, score) in enumerate(zip(symbols, scores), start=1):
        add_snap("2026-12-27T22:00:00+08:00", sym, rank, score)  # entry 12-28
        add_snap("2026-12-28T23:00:00+08:00", sym, rank, score)  # entry 12-29
        add_snap("2026-12-29T15:00:00+08:00", sym, rank, score)  # entry 12-30 pending
    _insert_signal("2026-12-27T22:00:00+08:00", "sz000001", "甲", 90.0, {})  # make build_signal_review non-empty
    hs = signal_review.build_high_score_review()
    assert hs["available"] is True
    cov = hs["coverage"]
    assert cov["snapshot_rows"] == 19  # 1 intraday + 18 last-of-day rows
    assert cov["unique_events"] == 18  # 6 + 6 + 6 (the earlier sh600000 snapshot is ignored)
    assert cov["evaluated_t1"] == 12
    assert cov["pending"] == 6
    assert cov["entry_days"] == 2
    s = hs["summary"]
    assert s["t1"]["n"] == 12 and s["t1"]["avg_pct"] == pytest.approx(1.5, abs=0.01)
    assert s["top5_score"]["n"] == 10
    # rank IC: day 1 +1, day 2 -1 -> mean 0.
    assert hs["summary"]["rank_ic_by_day"]["2026-12-28"] == pytest.approx(1.0, abs=0.01)
    assert hs["summary"]["rank_ic_by_day"]["2026-12-29"] == pytest.approx(-1.0, abs=0.01)
    assert s["rank_ic_mean"] == pytest.approx(0.0, abs=0.01)
    assert s["tone"] == "insufficient_sample" and s["sufficient_for_conclusion"] is False
    # The intraday sh600000 snapshot never enters the review.
    assert all(x["symbol"] != "sh600000" for x in hs["rows"])


def test_signal_review_separates_per_user_records_from_legacy_mixed_rows(review_db, monkeypatch):
    sessions = ["2026-12-25", "2026-12-28", "2026-12-29"]
    index_rows = [_row(d, 100, 100) for d in sessions]
    bars = {
        "sz000088": [_row("2026-12-25", 5.2, 5.23), _row("2026-12-28", 5.22, 5.41), _row("2026-12-29", 5.42, 5.45)],
        "sh603383": [_row("2026-12-25", 29.8, 29.94), _row("2026-12-28", 30.0, 28.4), _row("2026-12-29", 28.4, 28.61)],
    }
    monkeypatch.setattr(signal_review, "get_kline", _fake_kline(lambda s: index_rows if s == "sh000300" else bars.get(s, [])))
    monkeypatch.setattr(signal_review, "now_cn", lambda: datetime(2026, 12, 29, 19, 0, tzinfo=CN))
    plan = {"entry_low": 5.16, "entry_high": 5.33, "reference_price": 5.23}
    # Legacy row: no _meta, written before V3.9.6.
    _insert_signal("2026-12-27T22:00:00+08:00", "sz000088", "盐田港", 84.0, plan)
    # User A: entry 12-29 for 顶点软件, +0.74% open->close.
    _insert_signal("2026-12-28T13:00:00+08:00", "sh603383", "顶点软件", 85.0,
                   {"entry_low": 29.49, "entry_high": 30.54, "reference_price": 29.94}, meta={"user_id": "user_a", "settings_hash": "aaa"})
    # User B: entry 12-29 for 盐田港, +0.55% open->close.
    _insert_signal("2026-12-28T13:05:00+08:00", "sz000088", "盐田港", 84.0, plan, meta={"user_id": "user_b", "settings_hash": "bbb"})

    a = signal_review.build_signal_review(user_id="user_a")
    assert a["available"] is True and a["scope"] == "user"
    assert a["coverage"]["signal_rows"] == 1 and a["coverage"]["unique_events"] == 1
    assert a["rows"][0]["symbol"] == "sh603383"
    assert a["summary"]["t1"]["n"] == 1 and a["summary"]["t1"]["avg_pct"] == pytest.approx(0.74, abs=0.02)
    # Legacy mixed rows are surfaced separately, never merged into user_a's record.
    assert a["legacy"]["available"] is True
    assert a["legacy"]["coverage"]["evaluated_t1"] == 1
    assert a["legacy"]["summary"]["t1"]["avg_pct"] == pytest.approx(3.64, abs=0.02)
    # User B's row is invisible to user_a.
    assert all(x["symbol"] != "sz000088" for x in a["rows"])

    b = signal_review.build_signal_review(user_id="user_b")
    assert b["available"] is True and b["summary"]["t1"]["avg_pct"] == pytest.approx(0.55, abs=0.02)
    assert all(x["symbol"] != "sh603383" for x in b["rows"])

    # A user with no own rows still gets the high-score/legacy context and no false zero-record success.
    c = signal_review.build_signal_review(user_id="user_c")
    assert c["available"] is False and c["scope"] == "user"
    assert c["legacy"]["available"] is True
    assert "尚无专属" in c["reason"]
