"""V3.1 tests: broker-native conditional order worklist, local status tracking, exports and audit."""

from __future__ import annotations

import json

import pytest

from quantdesk import conditional_orders as co
from quantdesk import db


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "cond_test.db")
    db.init_db()
    return tmp_path / "cond_test.db"


def _payload():
    return {
        "meta": {"fetched_at": "2026-12-26T18:16:31+08:00"},
        "settings": {"capital": 10000.0, "max_position_pct": 50.0, "risk_per_trade_pct": 5.0, "reward_risk_ratio": 2.5, "min_score": 75.0},
        "action_plan": [
            {"symbol": "sz000088", "code": "000088", "name": "盐田港", "price": 5.23, "plan": {"entry_low": 5.16, "entry_high": 5.33, "stop_loss": 5.09, "stop_distance_pct": 4.42, "target_price": 5.93, "target_return_pct": 11.26, "reward_risk_ratio": 2.5, "shares": 300, "estimated_amount": 1599.0, "max_loss": 72.0}},
            {"symbol": "sz002245", "code": "002245", "name": "蔚蓝锂芯", "price": 10.9, "plan": {"entry_low": 10.74, "entry_high": 11.12, "stop_loss": 10.32, "stop_distance_pct": 7.18, "target_price": 13.12, "target_return_pct": 17.99, "reward_risk_ratio": 2.5, "shares": 100, "estimated_amount": 1112.0, "max_loss": 80.0}},
        ],
    }


def test_build_legs_buy_stop_target_for_each_candidate():
    legs = co.build_legs(_payload(), "cg_test", "今日券商条件单 · 测试")
    assert len(legs) == 6
    s = [x for x in legs if x["symbol"] == "sz000088"]
    assert [x["rule_type"] for x in s] == ["buy_dip", "stop_loss", "take_profit"]
    assert [x["side"] for x in s] == ["buy", "sell", "sell"]
    assert s[0]["trigger_low"] == 5.16 and s[0]["trigger_high"] == 5.33 and s[0]["limit_price"] == 5.33 and s[0]["shares"] == 300
    assert s[1]["trigger_type"] == "price_lte" and s[1]["trigger_price"] == 5.09 and s[1]["shares"] == 300
    assert s[2]["trigger_type"] == "price_gte" and s[2]["trigger_price"] == 5.93 and s[2]["shares"] == 300
    assert not any(x["status"] != "draft" for x in legs)
    assert "先触发者成交后" in s[2]["broker_instruction"]
    assert "尚未设置" not in s[1]["risk_note"] and "跳空低开" in s[1]["risk_note"]
    # Different stock has its own price levels and share lot.
    e = [x for x in legs if x["symbol"] == "sz002245"]
    assert e[0]["trigger_text"].startswith("10.74") and e[1]["trigger_price"] == 10.32 and e[2]["trigger_price"] == 13.12 and e[2]["shares"] == 100
    assert len({x["id"] for x in legs}) == 6


def test_ensure_package_workspace_status_preservation_and_exports(temp_db):
    payload = _payload()
    first = co.ensure_package(payload)
    assert first["reused"] is False and first["group_id"].startswith("cg_")
    ws = co.workspace(payload)
    g = ws["group"]
    assert g["legs"] == 6 and g["buy_legs"] == 2 and g["sell_legs"] == 4 and g["symbol_count"] == 2
    assert g["setting_progress"] == {"armed": 0, "triggered": 0, "total": 6}
    assert ws["execution_mode"] == "broker_native_conditional_orders"
    legs = ws["legs"]
    # Draft → armed with broker reference → triggered; audit chain records each transition.
    r = co.update_leg_status(legs[1]["id"], status="armed", broker="测试券商App", broker_ref="QD-0001", note="开盘前核对")
    assert r["status"] == "armed" and r["status_label"] == "已在券商设置"
    ws = co.workspace(payload)
    armed = next(x for x in ws["legs"] if x["id"] == legs[1]["id"])
    assert armed["status"] == "armed" and armed["broker"] == "测试券商App" and armed["broker_ref"] == "QD-0001" and armed["armed_at"]
    assert ws["group"]["setting_progress"]["armed"] == 1
    co.update_leg_status(legs[1]["id"], status="triggered")
    ws = co.workspace(payload)
    triggered = next(x for x in ws["legs"] if x["id"] == legs[1]["id"])
    assert triggered["status"] == "triggered" and triggered["triggered_at"] and triggered["armed_at"]
    assert ws["group"]["setting_progress"] == {"armed": 0, "triggered": 1, "total": 6}
    # Regenerate same snapshot with force: text fields refresh, confirmed status survives (not silently reset).
    again = co.ensure_package(payload, force=True)
    assert again["group_id"] == first["group_id"] and again["reused"] is False
    ws = co.workspace(payload)
    still = next(x for x in ws["legs"] if x["symbol"] == "sz000088" and x["rule_type"] == "stop_loss")
    assert still["id"] == legs[1]["id"] and still["status"] == "triggered" and still["broker_ref"] == "QD-0001"
    # Reset to draft clears timestamps.
    co.update_leg_status(still["id"], status="draft")
    ws = co.workspace(payload)
    reset = next(x for x in ws["legs"] if x["id"] == still["id"])
    assert reset["status"] == "draft" and reset["armed_at"] is None and reset["triggered_at"] is None
    # Invalid status rejected.
    with pytest.raises(ValueError):
        co.update_leg_status(still["id"], status="done")
    with pytest.raises(KeyError):
        co.update_leg_status("cond_missing", status="armed")
    # Exports: human-readable checklist and Excel-friendly CSV with BOM.
    txt, media_txt, fn = co.export_group(payload, fmt="txt")
    assert media_txt.startswith("text/plain") and fn.endswith(".txt")
    assert "券商条件单填写清单" in txt and "5.16 ≤ 最新价 ≤ 5.33" in txt and "最新价 ≤ 5.09" in txt and "最新价 ≥ 5.93" in txt
    assert "本清单不是券商委托" in txt and "先触发者成交后" in txt
    csv_text, media_csv, fn_csv = co.export_group(payload, fmt="csv")
    assert media_csv.startswith("text/csv") and fn_csv.endswith(".csv") and csv_text.startswith("\ufeff")
    assert len(csv_text.splitlines()) == 7 and "低吸买入（区间条件）" in csv_text and "目标止盈（全仓）" in csv_text
    assert co.workspace(payload)["group"]["status_counts"]["draft"] == 6
    assert db.verify_audit_chain()["ok"] is True
    events = [x["event"] for x in db.list_audit(None, 100)]
    assert "conditional.generated" in events and events.count("conditional.status") >= 3
    # At most latest 8 groups listed; one group here.
    assert len(co.workspace(payload)["groups"]) == 1


def test_empty_action_plan_does_not_invent_rules(temp_db):
    payload = {"meta": {"fetched_at": "x"}, "settings": {}, "action_plan": []}
    with pytest.raises(ValueError, match="没有可生成条件单"):
        co.ensure_package(payload)
    with pytest.raises(ValueError):
        co.workspace(payload)
    assert db.db_stats()["counts"]["conditional_rules"] == 0
