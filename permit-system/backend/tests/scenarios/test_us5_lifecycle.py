"""US5: INFO_REQUESTED, expiry/renewal, appeal, PDPA retention (T045)."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from src import clock, db
from src.domain import models as M
from src.orchestrator import scheduler
from tests.helpers import CLEAN_METRICS, b64

LA = "la.auth@example.lk"
SMALL = {**CLEAN_METRICS, "floor_area_sqm": 100}
BAD = {**SMALL, "setbacks_m": {"front": 1, "rear": 3, "left": 1.5, "right": 1.5}}


def permit_case(env):
    a, cid = env.submitted_case(metrics=SMALL)
    env.to_awaiting_inspection(cid)
    env.inspect(cid)
    env.decide(LA, cid, "APPROVE")
    return a, cid


def rejected_case(env):
    a, cid = env.submitted_case(metrics=BAD)
    env.to_awaiting_inspection(cid)
    env.inspect(cid, "ISSUES_FOUND", "front setback encroaches")
    env.decide(LA, cid, "REJECT", "Front setback below the configured minimum")
    return a, cid


def test_info_requested_round_trip_resumes_prior_state(env):
    a, cid = env.submitted_case(metrics=SMALL)
    env.to_awaiting_inspection(cid)
    env.inspect(cid)
    assert env.state(cid) == "DECISION_PENDING"
    env.decide(LA, cid, "REQUEST_INFO", "Please supply a drainage plan for the rear boundary")
    d = a.get(f"/cases/{cid}").json()
    assert d["state"] == "INFO_REQUESTED" and "drainage" in d["info_request_message"]
    assert any("අමතර" in m.subject for m in env.ws.sent)
    doc = env.upload(a, cid, "OTHER", {"legibility": 0.9})
    body = {"message": "attached", "document_ids": [doc], "idempotency_key": "ir-1"}
    r = a.post(f"/cases/{cid}/info-response", body)
    assert r.status_code == 200 and r.json()["state"] == "DECISION_PENDING"
    assert a.post(f"/cases/{cid}/info-response", body).status_code == 200  # idempotent replay
    h = env.api(LA).get(f"/cases/{cid}/handover").json()  # decision draft regenerated
    assert h["agent_recommendation"] == "APPROVE"


def test_expiry_reminders_expiry_and_renewal(env):
    a, cid = permit_case(env)
    a.post(f"/cases/{cid}/start-construction", {"idempotency_key": "sc"})
    clock.advance(timedelta(days=340))  # 25 days left (config: reminders at 60/30/7 days)
    assert scheduler.run_permit_expiry()["reminders"] == 1
    assert scheduler.run_permit_expiry()["reminders"] == 0  # idempotent
    assert any("කල් ඉකුත්වීමේ" in m.subject for m in env.ws.sent)
    clock.advance(timedelta(days=30))
    assert scheduler.run_permit_expiry()["expired"] == 1
    assert env.state(cid) == "PERMIT_EXPIRED"
    r = a.post(f"/cases/{cid}/renewal-request", {"requested_extension_months": 12, "work_started_evidence_doc_ids": [],
                                                   "idempotency_key": "r0"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "WORK_STARTED_PROOF_REQUIRED"
    ev = env.upload(a, cid, "AS_BUILT_PHOTO", {"legibility": 0.9})
    r = a.post(f"/cases/{cid}/renewal-request", {"requested_extension_months": 25, "work_started_evidence_doc_ids": [ev],
                                                   "idempotency_key": "r1"})
    assert r.json()["detail"]["code"] == "EXTENSION_CAP_EXCEEDED"
    r = a.post(f"/cases/{cid}/renewal-request", {"requested_extension_months": 12, "work_started_evidence_doc_ids": [ev],
                                                   "idempotency_key": "r2"})
    assert r.status_code == 202 and r.json()["state"] == "RENEWAL_REQUESTED"
    res = env.decide(LA, cid, "APPROVE_RENEWAL")
    assert res["new_state"] == "CONSTRUCTION"
    permit = a.get(f"/cases/{cid}").json()["permit"]
    assert permit["status"] == "ACTIVE" and permit["extension_months_used"] == 12


def test_renewal_past_grace_period_denied(env):
    a, cid = permit_case(env)
    clock.advance(timedelta(days=366 + 31))
    scheduler.run_permit_expiry()
    assert env.state(cid) == "PERMIT_EXPIRED"
    ev = env.upload(a, cid, "AS_BUILT_PHOTO", {"legibility": 0.9})
    r = a.post(f"/cases/{cid}/renewal-request", {"requested_extension_months": 6, "work_started_evidence_doc_ids": [ev],
                                                   "idempotency_key": "r"})
    assert r.json()["detail"]["code"] == "GRACE_PERIOD_PASSED"


def test_renewal_rejected_returns_to_expired(env):
    a, cid = permit_case(env)
    ev = env.upload(a, cid, "AS_BUILT_PHOTO", {"legibility": 0.9})
    assert a.post(f"/cases/{cid}/renewal-request", {"requested_extension_months": 6, "work_started_evidence_doc_ids": [ev],
                                                      "idempotency_key": "r"}).status_code == 202
    env.decide(LA, cid, "REJECT_RENEWAL", "No evidence of commenced construction on site")
    assert env.state(cid) == "PERMIT_EXPIRED"


def test_appeal_handover_window_and_uphold(env):
    a, cid = rejected_case(env)
    assert a.post(f"/cases/{cid}/appeal", {"grounds": "short", "idempotency_key": "a0"}).status_code == 422
    r = a.post(f"/cases/{cid}/appeal", {"grounds": "Survey shows the street line was re-gazetted in my favour", "idempotency_key": "a1"})
    assert r.status_code == 202 and r.json()["state"] == "APPEAL"
    h = env.api(LA).get(f"/cases/{cid}/handover").json()
    assert "APPLICANT_APPEAL_OR_DISPUTE" in h["handover_reasons"] and any(e["doc_type"] == "AUDIT_HISTORY" for e in h["evidence"])
    assert "REJECT" in h["available_options"]
    res = env.decide(LA, cid, "APPROVE", "Re-gazetted street line confirmed by survey department")
    assert res["new_state"] == "UNDER_REVIEW"  # re-review, never auto-approved


def test_appeal_window_closed(env):
    a, cid = rejected_case(env)
    clock.advance(timedelta(days=31))
    r = a.post(f"/cases/{cid}/appeal", {"grounds": "Late appeal on the same grounds", "idempotency_key": "a"})
    assert r.json()["detail"]["code"] == "APPEAL_WINDOW_CLOSED"


def test_pdpa_retention_anonymises_pii_but_keeps_audit(env):
    a, cid = rejected_case(env)
    assert scheduler.run_retention_sweep() == 0  # not yet due
    with db.session_scope() as s:
        before = [(h.id, h.rationale, h.officer_name_snapshot) for h in s.scalars(select(M.HumanDecision))]
    clock.advance(timedelta(days=91))
    assert scheduler.run_retention_sweep() == 1
    with db.session_scope() as s:
        ap = s.scalars(select(M.Applicant)).first()
        assert ap.full_name == "ANONYMISED" and ap.nic_encrypted is None and ap.phone is None and ap.anonymized_at
        after = [(h.id, h.rationale, h.officer_name_snapshot) for h in s.scalars(select(M.HumanDecision))]
        assert before == after  # immutable statutory trail untouched
    assert scheduler.run_retention_sweep() == 0


def test_clearance_sla_chase_and_breach(env):
    a, cid = env.submitted_case()  # 160 sqm -> FIRE clearance (manual email fallback)
    env.api(LA).post(f"/cases/{cid}/fee-confirmation")
    assert env.state(cid) == "AWAITING_CLEARANCES"
    assert len([m for m in env.ws.sent if "Clearance request" in m.subject]) == 1
    assert env.ws.sent[-1].attachments[0][0].endswith("packet.pdf")
    clock.advance(timedelta(days=15))  # past due (14d)
    assert scheduler.run_clearance_chase() == 1
    assert len([m for m in env.ws.sent if m.subject.startswith("Reminder")]) == 1
    assert scheduler.run_clearance_chase() == 1 and len([m for m in env.ws.sent if m.subject.startswith("Reminder")]) == 1  # interval not elapsed
    for _ in range(3):  # chase interval 5d, max 3 chases, then SLA breach
        clock.advance(timedelta(days=6))
        scheduler.run_clearance_chase()
    assert len([m for m in env.ws.sent if m.subject.startswith("Reminder")]) == 3
    assert env.state(cid) == "DECISION_PENDING"  # breach handed to the Authorised Officer
    assert env.api(LA).get(f"/cases/{cid}/handover").json()["agent_recommendation"] == "REJECT"


def test_clearance_portal_fallback(env):
    a, cid = env.submitted_case()
    env.api(LA).post(f"/cases/{cid}/fee-confirmation")
    with db.session_scope() as s:
        token = s.scalars(select(M.Clearance)).first().portal_token
    v = env.client.get(f"/api/v1/clearance-portal/{token}").json()
    assert v["agency_code"] == "FIRE" and "D-100" not in str(v) and "901234567V" not in str(v)
    r = env.client.post(f"/api/v1/clearance-portal/{token}/response", json={
        "status": "APPROVED", "conditions_text": "", "response_filename": "fire.pdf", "content_base64": b64({"legibility": 0.9})})
    assert r.status_code == 200, r.text
    assert env.state(cid) == "INSPECTION"
