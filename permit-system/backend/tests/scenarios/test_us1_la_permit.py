"""US1 / TC-01 clean approval, TC-04 rejection & tamper/mismatch halt, low-confidence handover (T019)."""
from __future__ import annotations

from src import db
from src.domain import enums as E
from src.domain import models as M
from tests.helpers import CLEAN_METRICS


def test_clean_approval_private_land(env):
    a, cid = env.submitted_case()
    # ENTITLEMENT_CHECK skipped for private land; registered with fee from RuleSet
    d = a.get(f"/cases/{cid}").json()
    assert d["state"] == "REGISTERED" and d["case_ref"].startswith("LA-PILOT-MC-")
    assert d["processing_fee_lkr"] == "2600.00"  # 1000 base + 10/sqm x 160 (fixture RuleSet A)
    env.to_awaiting_inspection(cid)
    assert env.state(cid) == "INSPECTION"
    env.inspect(cid)
    assert env.state(cid) == "DECISION_PENDING"
    h = env.api("la.auth@example.lk").get(f"/cases/{cid}/handover").json()
    assert h["agent_recommendation"] == "APPROVE" and "APPROVE" in h["available_options"]
    assert h["cited_rules"] and h["confidence_score"] > 0.7
    # zero autonomous approvals: nothing is approved until the officer decides
    assert env.state(cid) == "DECISION_PENDING"
    res = env.decide("la.auth@example.lk", cid, "APPROVE")
    assert res["new_state"] == "PERMIT_ISSUED" and res["permit_no"].startswith("PRM-")
    detail = a.get(f"/cases/{cid}").json()
    assert detail["permit"]["conditions"] == ["Install extinguishers"]
    # audit: every agent action carries the RuleSet version; decisions are by named humans
    with db.session_scope() as s:
        from sqlalchemy import select
        acts = s.scalars(select(M.AgentAction)).all()
        assert acts and all(x.ruleset_version == "2026.1.0" for x in acts)
        hds = s.scalars(select(M.HumanDecision)).all()
        assert {x.officer_role_snapshot for x in hds} >= {"APPLICANT", "LA_TECHNICAL_OFFICER", "LA_AUTHORISED_OFFICER"}
        assert all(x.officer_name_snapshot for x in hds)
    # trilingual: applicant prefers Sinhala -> permit notification rendered in si
    with db.session_scope() as s:
        n = s.scalars(select(M.Notification).filter_by(template_key="permit_issued")).first()
        assert n.language == E.Lang.SI and "බලපත්‍රය" in n.body_rendered
    assert any(m.subject.startswith("සංවර්ධන") for m in env.ws.sent)
    pdf = a.get(f"/cases/{cid}/permit.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_rejection_setback_violation(env):
    bad = {**CLEAN_METRICS, "floor_area_sqm": 100, "setbacks_m": {"front": 1, "rear": 3, "left": 1.5, "right": 1.5}}
    a, cid = env.submitted_case(metrics=bad)
    env.to_awaiting_inspection(cid)
    assert env.state(cid) == "INSPECTION"  # no clearance trigger at 100 sqm
    env.inspect(cid, "ISSUES_FOUND", "front setback encroaches on street line")
    h = env.api("la.auth@example.lk").get(f"/cases/{cid}/handover").json()
    assert h["agent_recommendation"] == "REJECT" and any(r["status"] == "FAIL" for r in h["cited_rules"])
    env.decide("la.auth@example.lk", cid, "REJECT", rationale=None, expect=422)  # refusal needs a reason
    res = env.decide("la.auth@example.lk", cid, "REJECT", "Front setback below configured minimum (zoning_setbacks.RES-1.front_min_m)")
    assert res["new_state"] == "REJECTED"
    assert any("අයදුම්පත" in m.subject for m in env.ws.sent)  # Sinhala refusal notice


def test_rejection_and_tamper_mismatch(env):
    a, cid = env.new_case()
    env.standard_docs(a, cid, overrides={"SURVEY_PLAN": {"fields": {"survey_plan_no": "SP-99", "lot_no": "L5"}}})
    env.drawing(a, cid)
    env.precheck(a, cid)
    # automated progression halted: applicant cannot submit
    r = env.submit(a, cid, expect=422)
    assert r.json()["detail"]["code"] == "HALTED_FOR_REVIEW"
    assert env.state(cid) == "DRAFT"
    la = env.api("la.auth@example.lk")
    h = la.get(f"/cases/{cid}/handover").json()
    assert "SUSPECTED_TAMPERING_OR_IDENTITY_MISMATCH" in h["handover_reasons"]
    assert h["halted"] and "REJECT" in h["available_options"]
    res = env.decide("la.auth@example.lk", cid, "REJECT", "Survey plan number does not match the application; suspected alteration")
    assert res["new_state"] == "REJECTED"
    with db.session_scope() as s:
        from sqlalchemy import select
        hd = s.scalars(select(M.HumanDecision).filter_by(decision=E.Decision.REJECT)).first()
        assert hd.rationale and hd.gate_name == E.Gate.LA_AUTHORISED_DECISION


def test_low_confidence_handover(env):
    a, cid = env.new_case()
    env.standard_docs(a, cid, overrides={"SURVEY_PLAN": {"legibility": 0.4, "fields": {"survey_plan_no": "SP-77"}}})
    env.drawing(a, cid)
    env.precheck(a, cid)
    h = env.api("la.auth@example.lk").get(f"/cases/{cid}/handover").json()
    assert "CONFIDENCE_BELOW_THRESHOLD" in h["handover_reasons"] and h["confidence_score"] <= 0.5
    env.submit(a, cid, expect=422)
    # officer verifies -> resumes automation
    res = env.decide("la.auth@example.lk", cid, "CONFIRM")
    assert res["new_state"] == "DRAFT"
    env.submit(a, cid)
    assert env.state(cid) == "REGISTERED"
