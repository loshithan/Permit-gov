"""T049 / SC-003: onboarding another Local Authority needs only RuleSet configuration (zero code changes)."""
from __future__ import annotations

import json

from src.domain.seed_sample_ruleset import sample_config
from tests.helpers import CLEAN_METRICS

M100 = {**CLEAN_METRICS, "floor_area_sqm": 100}


def test_same_application_different_authorities_different_outcomes(env):
    a1, c1 = env.submitted_case(metrics=M100, authority="LA-PILOT-MC")
    a2, c2 = env.submitted_case(metrics=M100, authority="LA-SECOND-UC")
    assert env.api("la.auth@example.lk").get(f"/cases/{c1}").json()["processing_fee_lkr"] == "2000.00"   # A: 1000 + 10 x 100
    assert env.api("la2.auth@example.lk").get(f"/cases/{c2}").json()["processing_fee_lkr"] == "4000.00"  # B: 2000 + 20 x 100
    env.api("la.auth@example.lk").post(f"/cases/{c1}/fee-confirmation")
    env.api("la2.auth@example.lk").post(f"/cases/{c2}/fee-confirmation")
    assert env.state(c1) == "INSPECTION"            # A: clearance trigger at >=150 sqm
    assert env.state(c2) == "AWAITING_CLEARANCES"   # B: clearance trigger at >=100 sqm, same code
    assert env.api("la2.auth@example.lk").get(f"/cases/{c1}").status_code == 403


def test_regulation_findings_differ_per_ruleset(env):
    # front setback 4m: passes A (3m), fails B (4.5m) - same code, different RuleSet
    for authority, officer, expect_fail in (("LA-PILOT-MC", "la.auth@example.lk", False), ("LA-SECOND-UC", "la2.auth@example.lk", True)):
        a, cid = env.submitted_case(metrics={**M100, "floor_area_sqm": 90}, authority=authority)
        env.api(officer).post(f"/cases/{cid}/fee-confirmation")
        tech = "la.tech@example.lk" if authority == "LA-PILOT-MC" else "la2.tech@example.lk"
        d = env.api(tech).get(f"/cases/{cid}").json()
        assert d["state"] == "INSPECTION"
        insp = d["inspections"][0]
        flagged = [i for i in insp["checklist_template"]["items"] if i["kind"] == "FLAGGED"]
        assert bool(flagged) == expect_fail


def test_onboard_authority_by_publishing_sheet_ruleset_only(env):
    admin = env.api("la2.admin@example.lk")
    rows = [["path", "value"]] + [[k, json.dumps(v)] for k, v in sample_config("A").items() if not k.startswith("_")]
    env.ws.sheets["sheet-1"] = rows
    r = admin.post("/admin/rulesets/sync", {"authority_id": env.ids["LA-SECOND-UC"], "sheet_id": "sheet-1"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["validation_errors"] == [] and out["diff"]
    env.ws.sheets["bad"] = [["fee_formula", "{}"]]
    bad = admin.post("/admin/rulesets/sync", {"authority_id": env.ids["LA-SECOND-UC"], "sheet_id": "bad"}).json()
    assert bad["validation_errors"]
    assert admin.post(f"/admin/rulesets/{bad['draft_ruleset_id']}/publish").status_code == 422
    assert env.api("la.admin@example.lk").post(f"/admin/rulesets/{out['draft_ruleset_id']}/publish").status_code == 403
    pub = admin.post(f"/admin/rulesets/{out['draft_ruleset_id']}/publish")
    assert pub.status_code == 200 and pub.json()["status"] == "PUBLISHED"
    assert admin.post(f"/admin/rulesets/{out['draft_ruleset_id']}/publish").status_code == 422  # immutable
    versions = admin.get(f"/admin/rulesets?authority_id={env.ids['LA-SECOND-UC']}").json()
    assert {v["status"] for v in versions} >= {"RETIRED", "PUBLISHED"}
    a, cid = env.submitted_case(metrics=M100, authority="LA-SECOND-UC")
    assert env.api("la2.auth@example.lk").get(f"/cases/{cid}").json()["processing_fee_lkr"] == "2000.00"  # variant A numbers now
