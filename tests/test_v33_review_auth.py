"""V3.3 tests: access-token protection and daily review / execution drift / defense throttle."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from quantdesk import db, review, simulation


def test_access_token_middleware(monkeypatch):
    monkeypatch.setenv("QUANTDESK_ACCESS_TOKEN", "unit-token-abc")
    from fastapi.testclient import TestClient
    from quantdesk.main import app

    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 401 and "访问口令" in r.json().get("detail", "")
        r = client.get("/api/health", headers={"Authorization": "Bearer wrong"})
        assert r.status_code == 401
        r = client.get("/api/health", headers={"Authorization": "Bearer unit-token-abc"})
        assert r.status_code == 200 and r.json().get("ok") is True
        # static shell can load; API remains protected
        assert client.get("/").status_code == 200
        assert client.get("/api/network").status_code == 401
        # CORS preflight must not require the token
        pre = client.options("/api/health", headers={"Origin": "http://localhost", "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "authorization"})
        assert pre.status_code == 200


def test_review_detects_gap_limit_skip_and_defense_pauses_new_buys(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "review_test.db")
    db.init_db()
    monkeypatch.setattr(simulation, "iso_now", lambda: "2026-12-27T13:00:00+08:00")
    # V3.8: account creation picks the previous close signal only outside weekday trading hours (real now_cn()).
    # Freeze now_cn() to a weekend afternoon so this test is independent of the wall clock (Monday midday runs).
    monkeypatch.setattr(simulation, "now_cn", lambda: datetime(2026, 12, 27, 16, 0, 0, tzinfo=timezone(timedelta(hours=8))))
    monkeypatch.setattr(review, "iso_now", lambda: "2026-12-28T16:00:00+08:00")
    test_strategy = {
        "id": "_test_review", "name": "复盘单元策略", "group": "improved", "source": "test", "buy_cn": "测试买入", "sell_cn": "测试卖出",
        "display_rule": "", "definition": "", "thesis": "",
        "buy": lambda x: x["date"].astype(str).isin(["2026-12-25", "2026-12-28"]),
        "sell": lambda x: pd.Series(False, index=x.index),
        "stop_loss_pct": None, "trail_stop_pct": None, "flow_required": False,
    }
    monkeypatch.setitem(simulation.STRATEGY_BY_ID, "_test_review", test_strategy)

    def frame(rows):
        d = pd.DataFrame(rows)
        d["limit_pct"] = 0.10
        return {"sz000001": {"meta": {"symbol": "sz000001", "code": "000001", "name": "测试股", "board": "主板"}, "df": d}}

    fri = frame([
        {"date": "2026-12-24", "open": 9.8, "close": 9.9, "high": 9.95, "low": 9.75, "ret1": 1.0},
        {"date": "2026-12-25", "open": 9.9, "close": 10.0, "high": 10.05, "low": 9.88, "ret1": 1.0},
    ])
    monkeypatch.setattr(simulation, "_features_for_simulation", lambda: (fri, "2026-12-25"))
    st = simulation.create_account("_test_review", "复盘测试盘", 100000.0)
    aid = st["account"]["id"]
    assert len(st["pending_orders"]) == 1

    # Monday opens limit-up (+10%) -> buy skipped; a new buy signal is generated at Monday close.
    mon = frame([
        {"date": "2026-12-24", "open": 9.8, "close": 9.9, "high": 9.95, "low": 9.75, "ret1": 1.0},
        {"date": "2026-12-25", "open": 9.9, "close": 10.0, "high": 10.05, "low": 9.88, "ret1": 1.0},
        {"date": "2026-12-28", "open": 11.0, "close": 10.8, "high": 11.0, "low": 10.7, "ret1": 8.0},
    ])
    monkeypatch.setattr(simulation, "_features_for_simulation", lambda: (mon, "2026-12-28"))
    rv = review.run_review(None, replay=True)
    assert rv["trade_date"] == "2026-12-28"
    a = next(x for x in rv["accounts"] if x["account_id"] == aid)
    assert a["execution"]["skipped"] == 1 and a["execution"]["gap_events"] == 1 and a["execution"]["limit_skips"] == 1
    row = next(x for x in a["execution"]["rows"] if x["signal_date"] == "2026-12-25" and x["action"] == "buy")
    assert row["next_open"] == 11.0 and row["next_close"] == 10.8
    assert row["open_gap_pct"] == pytest.approx(10.0, abs=0.01)
    assert row["status"] == "skipped" and "limit_skip" in row["flags"] and "open_gap" in row["flags"]
    codes = [t["code"] for t in a["triggers"]]
    assert "open_gap" in codes and "limit_skip" in codes
    assert a["suggested_defense"]["mode"] == "half" and a["status"] in ("watch", "warming", "alert")
    assert any("复盘" in x or "开盘" in x or "跳空" in x for x in a["recommendations"])
    # Review persisted and latest_review returns it.
    cached = review.latest_review()
    assert cached["trade_date"] == "2026-12-28" and any(x["account_id"] == aid for x in cached["accounts"])

    # Pause new entries: Tuesday's pending buy (from Monday close signal) must be skipped with an explicit reason.
    with pytest.raises(ValueError):
        simulation.set_defense_mode(aid, "invalid")
    st = simulation.set_defense_mode(aid, "paused", "unit test: review alert")
    assert st["account"]["params"]["defense_mode"] == "paused"
    tue = frame([
        {"date": "2026-12-24", "open": 9.8, "close": 9.9, "high": 9.95, "low": 9.75, "ret1": 1.0},
        {"date": "2026-12-25", "open": 9.9, "close": 10.0, "high": 10.05, "low": 9.88, "ret1": 1.0},
        {"date": "2026-12-28", "open": 11.0, "close": 10.8, "high": 11.0, "low": 10.7, "ret1": 8.0},
        {"date": "2026-12-29", "open": 10.7, "close": 10.9, "high": 11.0, "low": 10.6, "ret1": 0.93},
    ])
    monkeypatch.setattr(simulation, "_features_for_simulation", lambda: (tue, "2026-12-29"))
    st = simulation.run_account(aid)
    assert st["positions"] == [] and st["trades"] == []
    paused = [o for o in st["recent_orders"] if o["side"] == "buy" and o["status"] == "skipped" and "防守模式" in o["note"]]
    assert paused, [(o["side"], o["status"], o["note"]) for o in st["recent_orders"]]
    # half mode changes new-buy position size to ~10% of equity; verify via pending execution.
    st = simulation.set_defense_mode(aid, "half", "unit test: half")
    assert st["account"]["params"]["defense_mode"] == "half"
    # no new signal on Tuesday; extend the rule to also signal at Wednesday close so Thursday's buy runs under half mode.
    test_strategy["buy"] = lambda x: x["date"].astype(str).isin(["2026-12-25", "2026-12-28", "2026-12-30"])
    wed = frame([
        {"date": "2026-12-24", "open": 9.8, "close": 9.9, "high": 9.95, "low": 9.75, "ret1": 1.0},
        {"date": "2026-12-25", "open": 9.9, "close": 10.0, "high": 10.05, "low": 9.88, "ret1": 1.0},
        {"date": "2026-12-28", "open": 11.0, "close": 10.8, "high": 11.0, "low": 10.7, "ret1": 8.0},
        {"date": "2026-12-29", "open": 10.7, "close": 10.9, "high": 11.0, "low": 10.6, "ret1": 0.93},
        {"date": "2026-12-30", "open": 10.5, "close": 10.6, "high": 10.7, "low": 10.4, "ret1": -2.75},
        {"date": "2026-12-31", "open": 10.5, "close": 10.6, "high": 10.7, "low": 10.4, "ret1": 0.0},
    ])
    monkeypatch.setattr(simulation, "_features_for_simulation", lambda: (wed, "2026-12-31"))
    st = simulation.run_account(aid)
    # 10% of 100k / (10.5*1.0007) = ~950 shares -> 900-share lot under half mode (vs ~1900 full).
    assert len(st["positions"]) == 1 and st["positions"][0]["shares"] == 900
    assert st["account"]["params"]["defense_mode"] == "half"
