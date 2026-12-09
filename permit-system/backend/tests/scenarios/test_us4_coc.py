"""US4 / TC-05: CoC with deviations -> remediation -> CoC issued (T040)."""
from __future__ import annotations

from tests.helpers import CLEAN_METRICS

INSP = "coc.inspector@example.lk"
LA = "la.auth@example.lk"
SMALL = {**CLEAN_METRICS, "floor_area_sqm": 100}


def permit_case(env):
    a, cid = env.submitted_case(metrics=SMALL)
    env.to_awaiting_inspection(cid)
    env.inspect(cid)
    env.decide(LA, cid, "APPROVE")
    assert env.state(cid) == "PERMIT_ISSUED"
    assert a.post(f"/cases/{cid}/start-construction", {"idempotency_key": "sc-1"}).status_code == 200
    return a, cid


def as_built(env, a, cid, rear):
    m = {**SMALL, "setbacks_m": {"front": 4, "rear": rear, "left": 1.5, "right": 1.5}}
    env.drawing(a, cid, m, kind="AS_BUILT")
    photo = env.upload(a, cid, "AS_BUILT_PHOTO", {"legibility": 0.9})
    r = a.post(f"/cases/{cid}/coc-request", {"as_built_document_ids": [photo], "declaration_signed": True,
                                             "idempotency_key": env.key("coc")})
    assert r.status_code == 202, r.text


def test_coc_with_deviations_and_remediation(env):
    a, cid = permit_case(env)
    # coc request needs as-built evidence
    assert a.post(f"/cases/{cid}/coc-request", {"as_built_document_ids": [], "declaration_signed": True,
                                                "idempotency_key": "x"}).status_code == 422
    as_built(env, a, cid, rear=1.0)  # rear setback 1.0 vs approved 3.0, beyond configured tolerance
    assert env.state(cid) == "COC_INSPECTION"
    ins = env.api(INSP)
    h = ins.get(f"/cases/{cid}/handover").json()
    assert h["agent_recommendation"] == "REFUSE_COC"
    assert any("coc_tolerances" in c["clause"] and c["status"] == "FAIL" for c in h["cited_rules"])
    assert "SITE_INSPECTION_REQUIRED" in h["handover_reasons"]
    # CoC cannot be decided before on-site findings are recorded; agents never issue
    env.decide(INSP, cid, "ISSUE_COC", "premature", expect=422)
    detail = ins.get(f"/cases/{cid}").json()
    iid = [i for i in detail["inspections"] if i["type"] == "COC_FINAL"][0]["id"]
    r = ins.post(f"/cases/{cid}/inspections/{iid}/findings", {
        "outcome": "DEVIATIONS_FOUND", "checklist_results": {}, "photo_document_ids": [], "notes": "rear setback encroachment",
        "deviations": [{"clause": "coc_tolerances.setback_m (rear)", "expected": "3.0", "observed": "1.0", "severity": "MAJOR"}],
        "idempotency_key": "f-1"})
    assert r.status_code == 200, r.text
    env.decide(INSP, cid, "ISSUE_COC", "cannot issue", expect=422)  # deviations recorded
    res = env.decide(INSP, cid, "REFUSE_COC", "Rear setback deviation exceeds configured tolerance")
    assert res["new_state"] == "DEVIATIONS_FOUND"
    assert any("අපගමන" in m.subject for m in env.ws.sent)  # deviation notice in applicant's language (si)
    d = a.get(f"/cases/{cid}").json()
    assert d["certificate"]["status"] == "REFUSED_DEVIATIONS" and d["certificate"]["deviations"]
    # remediation and re-request
    as_built(env, a, cid, rear=3.0)
    assert env.state(cid) == "COC_INSPECTION"
    h2 = ins.get(f"/cases/{cid}/handover").json()
    assert h2["agent_recommendation"] == "ISSUE_COC"
    detail = ins.get(f"/cases/{cid}").json()
    iid2 = [i for i in detail["inspections"] if i["outcome"] == "SCHEDULED"][0]["id"]
    assert ins.post(f"/cases/{cid}/inspections/{iid2}/findings", {
        "outcome": "PASSED", "checklist_results": {"rear": True}, "photo_document_ids": [], "notes": "",
        "idempotency_key": "f-2"}).status_code == 200
    res = env.decide(INSP, cid, "ISSUE_COC")
    assert res["new_state"] == "COC_ISSUED" and res["coc_no"].startswith("COC-")
    d = a.get(f"/cases/{cid}").json()
    assert d["certificate"]["status"] == "ISSUED"
    assert a.get(f"/cases/{cid}/certificate.pdf").content.startswith(b"%PDF")


def test_only_inspector_role_can_decide_coc(env):
    a, cid = permit_case(env)
    as_built(env, a, cid, rear=3.0)
    h = env.api(LA).get(f"/cases/{cid}/handover")
    assert h.status_code == 403  # LA authorised officer is not the CoC gate
