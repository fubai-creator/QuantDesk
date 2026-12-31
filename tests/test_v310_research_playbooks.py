"""V3.10 research playbooks payload must stay honest and never auto-live."""
from __future__ import annotations

from quantdesk import research_playbooks


def test_research_playbooks_contract_and_no_auto_live():
    data = research_playbooks.public_playbooks()
    assert data["version"] == research_playbooks.PLAYBOOK_VERSION
    assert data["disclaimer"] and ("不构成投资建议" in data["disclaimer"] or "不是投资建议" in data["disclaimer"])
    assert "不得自动进入真实交易" in data["auto_live_notice"] or "不" in data["auto_live_notice"]
    schools = data["masters"]
    assert len(schools) == 5
    ids = {s["id"] for s in schools}
    assert {"buffett_munger", "simons", "oneil_minervini", "soros_dalio", "a_share_youzi"} <= ids
    assert all(s["auto_live_allowed"] is False for s in schools)
    assert all(s["claim_level"] in research_playbooks.CLAIM_SHORT for s in schools)
    assert all(s["claim_tone"] in {"ok", "info", "warn", "danger", "muted"} for s in schools)
    # Paper portfolios are explicitly paper/observer/design only.
    assert len(data["paper_portfolios"]) == 5
    assert all(p["auto_live_allowed"] is False for p in data["paper_portfolios"])
    assert all("paper" in p["id"] for p in data["paper_portfolios"])
    # Master evidence includes the negative/neutral 17-month tests and their limits.
    kr = data["masters_local_tests"]["key_results"]
    assert {"mom_12_1", "trend_template", "lowvol_60", "ey_fwd"} <= set(kr)
    assert kr["trend_template"]["head_net_100k_total_pct"] < kr["trend_template"]["ew_total_pct"]
    assert data["masters_local_tests"]["limitations"]
    # High-score forward findings should carry the fixed completeness/execution fields.
    fwd = data["forward_review_findings"]
    assert fwd["coverage"]["evaluated_t1"] >= 200
    assert "execution_ok_events" in fwd["coverage"]
    assert "t2_net_10w" in fwd["summary"]
    assert "execution_ok_t2_net_10w" in fwd["summary"]
    # The distilled youzi section must never claim guaranteed returns or auto-live.
    y = data["youzi"]
    assert y.get("auto_live_allowed") is False
    # The quantitative youzi test must not promote any auto-live rule; only exclusion guards.
    yq = data["youzi_quant"]
    assert yq["status"] == "ready" and yq["auto_live_allowed"] is False
    assert yq["candidates"] == []
    assert len(yq["exclusion_guards"]) >= 1
    assert all(g.get("status") for g in yq["exclusion_guards"])


def test_research_playbooks_are_deep_copied():
    a = research_playbooks.public_playbooks()
    a["masters"][0]["claim_level"] = "tampered"
    b = research_playbooks.public_playbooks()
    assert b["masters"][0]["claim_level"] != "tampered"
