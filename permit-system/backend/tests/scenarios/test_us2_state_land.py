"""US2 / TC-02: State grant & State permit entitlement gate, arrears/conditions flags, DS isolation (T030)."""
from __future__ import annotations

import pytest

from src import db
from src.domain import models as M

DS = "ds.officer@example.lk"


def _ledger(env, cid, arrears=0):
    ds = env.api(DS)
    env.upload(ds, cid, "DS_REGISTER_EXTRACT", {"legibility": 0.95, "arrears_amount": arrears})


@pytest.mark.parametrize("land", ["State grant", "State permit"])
def test_state_grant_entitlement_gate(env, land):
    a, cid = env.submitted_case(land=land)
    assert env.state(cid) == "ENTITLEMENT_CHECK"  # not REGISTERED: LA registration is blocked
    la = env.api("la.auth@example.lk")
    assert la.post(f"/cases/{cid}/fee-confirmation").status_code == 422
    _ledger(env, cid)
    h = env.api(DS).get(f"/cases/{cid}/handover").json()
    assert h["agent_recommendation"] == "CONFIRM_ENTITLEMENT" and "STATUTORY_DECISION_REQUIRED" in h["handover_reasons"]
    assert env.state(cid) == "ENTITLEMENT_CHECK"  # agents never confirm
    res = env.decide(DS, cid, "CONFIRM_ENTITLEMENT")
    assert res["new_state"] == "REGISTERED"
    d = a.get(f"/cases/{cid}").json()
    assert d["case_ref"] and d["state"] == "REGISTERED"


def test_arrears_conflict_and_reasoned_override(env):
    a, cid = env.submitted_case(land="State grant")
    _ledger(env, cid, arrears=5000)
    h = env.api(DS).get(f"/cases/{cid}/handover").json()
    assert h["agent_recommendation"] == "REFUSE_ENTITLEMENT"
    env.decide(DS, cid, "CONFIRM_ENTITLEMENT", rationale=None, expect=422)  # departure needs a reason
    env.decide(DS, cid, "CONFIRM_ENTITLEMENT", rationale="short", expect=422)
    res = env.decide(DS, cid, "CONFIRM_ENTITLEMENT", rationale="Arrears settled at counter; receipt R-55 verified")
    assert res["departed_from_recommendation"] is True and res["new_state"] == "REGISTERED"


def test_refusal_notifies_applicant_trilingual(env):
    a, cid = env.submitted_case(land="State permit")
    _ledger(env, cid, arrears=1200)
    h = env.api(DS).get(f"/cases/{cid}/handover").json()
    assert h["agent_recommendation"] == "REFUSE_ENTITLEMENT"
    res = env.decide(DS, cid, "REFUSE_ENTITLEMENT", "Annual payments outstanding according to the DS register")
    assert res["new_state"] == "REJECTED"
    assert any("අයිතිය" in m.subject for m in env.ws.sent)


def test_identity_mismatch_halts_before_submission(env):
    """Intake already catches a holder NIC that differs from the applicant's; submission stays blocked."""
    a, cid = env.new_case(land="State permit")
    env.standard_docs(a, cid, "State permit", {"LDO_PERMIT": {"fields": {"nic": "111111111V", "survey_plan_no": "SP-77"}}})
    env.drawing(a, cid)
    env.precheck(a, cid)
    env.submit(a, cid, expect=422)


def test_conditions_conflict_flagged(env):
    a, cid = env.new_case(land="State grant")
    env.standard_docs(a, cid, "State grant", {"LDO_GRANT": {"conditions": [{"id": "LDO-USE-1", "kind": "use", "value": "agriculture"}]}})
    env.drawing(a, cid)
    env.precheck(a, cid)
    env.submit(a, cid)
    _ledger(env, cid)
    h = env.api(DS).get(f"/cases/{cid}/handover").json()
    assert h["agent_recommendation"] == "REFUSE_ENTITLEMENT"
    assert "RULE_CONFLICT_OR_MISSING" in h["handover_reasons"]


def test_request_info_round_trip_from_ds(env):
    a, cid = env.submitted_case(land="State grant")
    env.decide(DS, cid, "REQUEST_INFO", "Please upload the latest annual payment receipts")
    assert env.state(cid) == "INFO_REQUESTED"
    r = a.post(f"/cases/{cid}/info-response", {"message": "uploaded", "document_ids": [], "idempotency_key": "info-1"})
    assert r.status_code == 200 and r.json()["state"] == "ENTITLEMENT_CHECK"


def test_cross_institution_isolation_is_blocked_and_logged(env):
    # private (LA-only) case: DS officer must get 403 everywhere
    a, private_cid = env.submitted_case()
    ds = env.api(DS)
    assert ds.get(f"/cases/{private_cid}/handover").status_code == 403
    assert ds.get(f"/cases/{private_cid}").status_code == 403
    assert ds.get("/cases").json() == []
    with db.session_scope() as s:
        from sqlalchemy import select
        events = [e for e in s.scalars(select(M.SecurityEvent).filter_by(case_id=private_cid)) if e.role == "DS_LAND_OFFICER"]
        assert len(events) >= 2 and all(e.action in ("view_handover", "view_case") for e in events)
    # LA officer of another authority cannot see it either
    assert env.api("la2.auth@example.lk").get(f"/cases/{private_cid}").status_code == 403
    # after confirmation, DS keeps only the statutory entitlement slice (no LA deliberations)
    a2, sg = env.submitted_case(land="State grant")
    _ledger(env, sg)
    env.decide(DS, sg, "CONFIRM_ENTITLEMENT")
    env.api("la.auth@example.lk").post(f"/cases/{sg}/fee-confirmation")
    d = ds.get(f"/cases/{sg}").json()
    assert all(t.get("pool") in (None, "DIVISIONAL_SECRETARIAT") for t in d["timeline"])
    assert all(t.get("gate") in (None, "DS_ENTITLEMENT") for t in d["timeline"])
    assert "inspections" in d and d["inspections"] == []
    # DS handover is no longer available once the LA stage is under way
    assert ds.get(f"/cases/{sg}/handover").status_code in (403, 404)
