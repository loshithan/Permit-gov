"""US3 / TC-03: UDA escalation (direct enforcement + officer escalation) and return to LA (T035)."""
from __future__ import annotations

from src import db
from src.domain import models as M
from tests.helpers import CLEAN_METRICS

UDA = "uda.director@example.lk"
LA = "la.auth@example.lk"


def test_uda_escalation_and_return(env):
    big = {**CLEAN_METRICS, "floor_area_sqm": 520}
    a, cid = env.submitted_case(metrics=big)
    la = env.api(LA)
    assert la.post(f"/cases/{cid}/fee-confirmation").status_code == 200
    assert env.state(cid) == "ESCALATED_TO_UDA"  # direct to UDA Enforcement, no LA decision first
    h = env.api(UDA).get(f"/cases/{cid}/handover").json()
    assert h["gate_name"] == "UDA_COMMITTEE_DECISION" and h["agent_recommendation"] == "APPROVE"
    assert "STATUTORY_DECISION_REQUIRED" in h["handover_reasons"]
    res = env.decide(UDA, cid, "APPROVE", conditions=["Provide on-site detention tank"])
    assert res["new_state"] == "APPROVED"  # agents/UDA never issue; LA officer executes issuance
    res = env.decide(LA, cid, "APPROVE")
    assert res["new_state"] == "PERMIT_ISSUED"
    d = a.get(f"/cases/{cid}").json()
    assert "Provide on-site detention tank" in d["permit"]["conditions"]


def test_officer_escalation_committee_paper_and_variance_override(env):
    bad = {**CLEAN_METRICS, "floor_area_sqm": 100, "setbacks_m": {"front": 1, "rear": 3, "left": 1.5, "right": 1.5}}
    a, cid = env.submitted_case(metrics=bad)
    env.to_awaiting_inspection(cid)
    env.inspect(cid, "ISSUES_FOUND", "front setback encroaches, variance needed")
    # escalating departs from the agent's REJECT recommendation -> reason mandatory
    env.decide(LA, cid, "ESCALATE", rationale=None, expect=422)
    res = env.decide(LA, cid, "ESCALATE", "Setback variance falls under UDA interpretation, committee to decide")
    assert res["new_state"] == "ESCALATED_TO_UDA"
    h = env.api(UDA).get(f"/cases/{cid}/handover").json()
    assert h["agent_recommendation"] == "REJECT" and any(r["status"] == "FAIL" for r in h["cited_rules"])
    assert any(e["doc_type"] == "COMMITTEE_PAPER_DRAFT" for e in h["evidence"])
    env.decide(UDA, cid, "APPROVE", rationale=None, expect=422)
    env.decide(UDA, cid, "APPROVE", "Variance acceptable given plot geometry; minuted by Sub Committee", conditions=["Screen wall"])
    assert env.state(cid) == "APPROVED"
    with db.session_scope() as s:
        from sqlalchemy import select
        paper = s.scalars(select(M.Document).filter_by(doc_type="COMMITTEE_PAPER")).first()
        assert paper and paper.docs_doc_id.startswith("doc-")
    assert env.ws.docs and all("DRAFT" in body for _, body, _ in env.ws.docs.values())


def test_uda_reject_returns_refusal_to_applicant(env):
    big = {**CLEAN_METRICS, "floor_area_sqm": 520}
    a, cid = env.submitted_case(metrics=big)
    env.api(LA).post(f"/cases/{cid}/fee-confirmation")
    env.decide(UDA, cid, "REJECT", "Conflicts with gazetted area plan")
    assert env.state(cid) == "REJECTED"


def test_uda_isolation_from_unescalated_and_ds_data(env):
    a, cid = env.submitted_case()
    assert env.api(UDA).get(f"/cases/{cid}").status_code == 403
    assert env.api(UDA).get(f"/cases/{cid}/handover").status_code == 403
