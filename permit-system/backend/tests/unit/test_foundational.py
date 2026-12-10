"""T017: foundational guarantees - state machine, human authority, isolation, audit, idempotency, locale parity."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from src import clock, db
from src.config import get_settings
from src.domain import enums as E
from src.domain import models as M
from src.llm.provider import VertexAIForbiddenError, assert_no_vertex_ai
from src.locales import renderer
from src.orchestrator import dispatcher, service, slices
from src.orchestrator import state_machine as sm
from src.pools.common import base_supervisor as bs
from src.pools.common.contracts import sign
from tests.helpers import CLEAN_METRICS

LA = "la.auth@example.lk"
SMALL = {**CLEAN_METRICS, "floor_area_sqm": 100}


# ---------- state machine ----------
def test_state_machine_rejects_agent_driven_approval(env):
    a, cid = env.submitted_case(metrics=SMALL)
    with db.session_scope() as s:
        case = s.get(M.Case, uuid.UUID(cid))
        for event in ("APPROVE", "REJECT", "PERMIT_ISSUE", "COC_ISSUE"):
            with pytest.raises(sm.TransitionError):
                sm.apply(s, case, event)


def test_state_machine_optimistic_lock(env):
    a, cid = env.submitted_case(metrics=SMALL)
    with db.session_scope() as s:
        case = s.get(M.Case, uuid.UUID(cid))
        ev = sm.allowed_events(case.state)[0]
        with pytest.raises(sm.ConflictError):
            sm.apply(s, case, ev, expected_version=case.state_version + 5)


def test_decision_stale_version_returns_409(env):
    a, cid = env.submitted_case(metrics=SMALL)
    env.to_awaiting_inspection(cid)
    env.inspect(cid)
    o = env.api(LA)
    h = o.get(f"/cases/{cid}/handover").json()
    r = o.post(f"/cases/{cid}/decisions", {"gate_name": h["gate_name"], "decision": "APPROVE", "idempotency_key": env.key(),
                                            "expected_state_version": h["state_version"] - 1})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "STATE_VERSION_CONFLICT"


# ---------- human authority ----------
def test_override_requires_rationale(env):
    a, cid = env.submitted_case(metrics=SMALL)
    env.to_awaiting_inspection(cid)
    env.inspect(cid)
    r = env.decide(LA, cid, "REJECT", "short", expect=422)
    assert r["detail"]["code"] == "RATIONALE_REQUIRED"
    env.decide(LA, cid, "REJECT", None, expect=422)
    assert env.state(cid) == "DECISION_PENDING"  # nothing recorded
    with db.session_scope() as s:  # DB CHECK is the second line of defence
        case = s.get(M.Case, uuid.UUID(cid))
        officer = s.scalars(select(M.OfficerAccount).filter_by(email=LA)).one()
        bad = M.HumanDecision(case_id=case.id, officer_id=str(officer.id), officer_name_snapshot="x", officer_role_snapshot=officer.role.value,
                              gate_name=E.Gate.LA_AUTHORISED_DECISION, decision=E.Decision.APPROVE, idempotency_key="db-check",
                              departed_from_recommendation=True, rationale="no", state_before=case.state.value)
        s.add(bad)
        with pytest.raises((IntegrityError, DBAPIError)):
            s.flush()
        s.rollback()


def test_wrong_role_cannot_decide(env):
    a, cid = env.submitted_case(metrics=SMALL)
    env.to_awaiting_inspection(cid)
    env.inspect(cid)
    h = env.api(LA).get(f"/cases/{cid}/handover").json()
    tech = env.api("la.tech@example.lk")
    r = tech.post(f"/cases/{cid}/decisions", {"gate_name": h["gate_name"], "decision": "APPROVE", "idempotency_key": env.key(),
                                               "expected_state_version": h["state_version"]})
    assert r.status_code == 403
    assert env.count(M.SecurityEvent) >= 1


def test_decision_is_idempotent(env):
    a, cid = env.submitted_case(metrics=SMALL)
    env.to_awaiting_inspection(cid)
    env.inspect(cid)
    o = env.api(LA)
    h = o.get(f"/cases/{cid}/handover").json()
    body = {"gate_name": h["gate_name"], "decision": "APPROVE", "idempotency_key": "same-key-1", "expected_state_version": h["state_version"]}
    r1 = o.post(f"/cases/{cid}/decisions", body)
    n = env.count(M.HumanDecision, case_id=uuid.UUID(cid))
    r2 = o.post(f"/cases/{cid}/decisions", body)
    assert r1.status_code == r2.status_code == 200 and r1.json() == r2.json()
    assert env.count(M.HumanDecision, case_id=uuid.UUID(cid)) == n
    assert env.count(M.Permit) == 1


# ---------- no Vertex AI ----------
def test_no_vertex_ai_enforced(monkeypatch):
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
    with pytest.raises(VertexAIForbiddenError):
        assert_no_vertex_ai()
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "FALSE")
    assert_no_vertex_ai()


def test_vertex_ai_module_is_refused(monkeypatch):
    import sys
    import types
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "FALSE")
    monkeypatch.setitem(sys.modules, "vertexai", types.ModuleType("vertexai"))
    with pytest.raises(VertexAIForbiddenError):
        assert_no_vertex_ai()


# ---------- RBAC / pool isolation ----------
def test_rbac_institution_isolation(env):
    a, cid = env.submitted_case(metrics=SMALL)
    before = env.count(M.SecurityEvent)
    assert env.api("la2.auth@example.lk").get(f"/cases/{cid}").status_code == 403
    assert env.api("other.applicant@example.lk").get(f"/cases/{cid}").status_code == 403
    assert env.count(M.SecurityEvent) >= before + 2


def test_scoped_slice_contains_only_pool_documents(env):
    a, cid = env.submitted_case(metrics=SMALL)
    with db.session_scope() as s:
        jobs = s.scalars(select(M.PoolJob).where(M.PoolJob.case_id == uuid.UUID(cid))).all()
        assert jobs
        for j in jobs:
            slice_ = j.payload_json["scoped_case_slice"]
            assert "applicant" not in slice_
            if j.target_pool not in (E.Pool.INTAKE, E.Pool.DIVISIONAL_SECRETARIAT):  # only identity checkers see the NIC
                assert "901234567" not in str(slice_), j.target_pool
                assert all(d["doc_type"] not in ("LDO_GRANT", "LDO_PERMIT", "DS_REGISTER_EXTRACT") for d in slice_["document_refs"])


# ---------- append-only audit ----------
def test_audit_tables_are_append_only(env):
    a, cid = env.submitted_case(metrics=SMALL)
    with db.session_scope() as s:
        assert s.scalars(select(M.AgentAction)).first() is not None
    with db.session_scope() as s:
        with pytest.raises((DBAPIError, IntegrityError)):
            s.execute(text("DELETE FROM agent_actions"))
            s.flush()
        s.rollback()
    with db.session_scope() as s:
        with pytest.raises((DBAPIError, IntegrityError)):
            s.execute(text("UPDATE agent_actions SET confidence_score = 1.0"))
            s.flush()
        s.rollback()


def test_human_decision_immutable(env):
    a, cid = env.submitted_case(metrics=SMALL)
    env.to_awaiting_inspection(cid)
    env.inspect(cid)
    env.decide(LA, cid, "APPROVE")
    with db.session_scope() as s:
        with pytest.raises((DBAPIError, IntegrityError)):
            s.execute(text("UPDATE human_decisions SET rationale = 'tampered rationale'"))
            s.flush()
        s.rollback()
    with db.session_scope() as s:
        with pytest.raises((DBAPIError, IntegrityError)):
            s.execute(text("DELETE FROM human_decisions"))
            s.flush()
        s.rollback()


# ---------- RuleSet integrity ----------
def test_ruleset_checksum_tamper_detected(env):
    with db.session_scope() as s:
        rs = s.scalars(select(M.RuleSet).filter_by(status=E.RuleSetStatus.PUBLISHED)).first()
        slices.engine_for(rs)  # intact
        rs.config_json = {**rs.config_json, "tampered": True}
        with pytest.raises(slices.RuleSetIntegrityError):
            slices.engine_for(rs)
        s.rollback()


def test_sample_rulesets_are_tagged_placeholder(env):
    with db.session_scope() as s:
        for rs in s.scalars(select(M.RuleSet)):
            assert "PLACEHOLDER_CONFIRM_WITH_INSTITUTION" in str(rs.config_json)


# ---------- dispatcher: crash / retry / idempotent callbacks ----------
def test_dispatcher_retry_after_pool_crash(env, monkeypatch):
    class Boom:
        def handle(self, payload):
            raise RuntimeError("pool crashed")

    real = dispatcher._supervisor
    monkeypatch.setattr(dispatcher, "_supervisor", lambda pool: Boom())
    a, cid = env.new_case()
    env.standard_docs(a, cid)
    env.drawing(a, cid, SMALL)
    env.precheck(a, cid)
    with db.session_scope() as s:
        job = s.scalars(select(M.PoolJob).where(M.PoolJob.case_id == uuid.UUID(cid))).first()
        assert job.status == E.JobStatus.PENDING and job.attempts == 1 and "pool crashed" in job.last_error
    monkeypatch.setattr(dispatcher, "_supervisor", real)
    clock.advance(timedelta(seconds=30))
    dispatcher.flush_jobs()
    with db.session_scope() as s:
        assert all(j.status == E.JobStatus.COMPLETED for j in s.scalars(select(M.PoolJob).where(M.PoolJob.case_id == uuid.UUID(cid))))


def test_dispatcher_dead_letters_after_max_attempts(env, monkeypatch):
    class Boom:
        def handle(self, payload):
            raise RuntimeError("always fails")

    monkeypatch.setattr(dispatcher, "_supervisor", lambda pool: Boom())
    a, cid = env.new_case()
    env.standard_docs(a, cid)
    env.drawing(a, cid, SMALL)
    env.precheck(a, cid)
    for _ in range(get_settings().max_job_attempts + 1):
        clock.advance(timedelta(hours=1))
        dispatcher.flush_jobs()
    with db.session_scope() as s:
        job = s.scalars(select(M.PoolJob).where(M.PoolJob.case_id == uuid.UUID(cid))).first()
        assert job.status == E.JobStatus.FAILED_DLQ


def test_stale_dispatched_jobs_are_requeued(env):
    a, cid = env.new_case()
    with db.session_scope() as s:
        case = s.get(M.Case, uuid.UUID(cid))
        job = slices.enqueue_job(s, case, E.Pool.INTAKE, E.TaskType.GENERATE_CHECKLIST)
        job.status = E.JobStatus.DISPATCHED
        job.created_at = clock.now() - timedelta(hours=1)
        jid = job.id
    assert dispatcher.requeue_stale() == 1
    with db.session_scope() as s:
        assert s.get(M.PoolJob, jid).status == E.JobStatus.PENDING


def _first_completed_job_envelope(env, cid):
    with db.session_scope() as s:
        job = s.scalars(select(M.PoolJob).where(M.PoolJob.case_id == uuid.UUID(cid), M.PoolJob.status == E.JobStatus.COMPLETED,
                                                M.PoolJob.target_pool == E.Pool.INTAKE,
                                                M.PoolJob.task_type == E.TaskType.RUN_INTAKE_PRECHECK)).first()
        return dispatcher._supervisor(job.target_pool).handle(job.payload_json)


def test_idempotent_pool_replay(env):
    a, cid = env.submitted_case(metrics=SMALL)
    envelope = _first_completed_job_envelope(env, cid)
    n_actions = env.count(M.AgentAction, case_id=uuid.UUID(cid))
    state = env.state(cid)
    assert service.apply_callback(envelope) == {"status": "duplicate"}
    assert env.count(M.AgentAction, case_id=uuid.UUID(cid)) == n_actions and env.state(cid) == state


def test_callback_endpoint_requires_valid_hmac(env):
    a, cid = env.submitted_case(metrics=SMALL)
    envelope = _first_completed_job_envelope(env, cid)
    raw = envelope.model_dump_json().encode()
    r = env.client.post("/internal/pools/callbacks", content=raw, headers={"X-Pool-Signature": "bad", "Content-Type": "application/json"})
    assert r.status_code == 401
    r = env.client.post("/internal/pools/callbacks", content=raw, headers={"X-Pool-Signature": sign(raw, "test-secret"),
                                                                           "Content-Type": "application/json"})
    assert r.status_code == 200 and r.json()["status"] == "duplicate"


def test_callback_suggesting_human_gated_state_is_rejected(env):
    a, cid = env.submitted_case(metrics=SMALL)
    envelope = _first_completed_job_envelope(env, cid)
    forged = envelope.model_copy(update={"next_suggested_state": "PERMIT_ISSUED"})
    with db.session_scope() as s:  # make the replay look un-applied so the guard (not the dedupe) is exercised
        job = s.scalars(select(M.PoolJob).filter_by(idempotency_key=envelope.idempotency_key)).one()
        job.status = E.JobStatus.DISPATCHED
    with pytest.raises(Exception) as ei:
        service.apply_callback(forged)
    assert "PROHIBITED_AGENT_ACTION" in str(getattr(ei.value, "detail", ei.value))


# ---------- prohibited agent actions ----------
def test_guardrail_blocks_statutory_claims():
    for bad in ({"note": "I hereby approve this application"}, {"x": ["this agent will issue the permit"]},
                {"approved_by": "agent-7"}):
        with pytest.raises(bs.ProhibitedActionError):
            bs.scan_for_prohibited(bad)
    bs.scan_for_prohibited({"note": "Recommend APPROVE; officer to decide", "setbacks": {"front": 4}})


# ---------- trilingual parity ----------
def test_every_template_has_si_ta_en_with_same_placeholders():
    for key, langs in renderer.TEMPLATES.items():
        assert set(langs) == {"si", "ta", "en"}, key
        ph = {lang: renderer.placeholders(subj) | renderer.placeholders(body) for lang, (subj, body) in langs.items()}
        assert ph["si"] == ph["ta"] == ph["en"], f"placeholder mismatch in {key}: {ph}"


def test_every_state_label_is_trilingual():
    for state in E.CaseState:
        for lang in ("si", "ta", "en"):
            assert renderer.state_label(state.value, lang)


def test_render_never_falls_back_silently():
    with pytest.raises(renderer.MissingTemplateError):
        renderer.render("permit_issued", "fr", {})


# ---------- queue-mode wiring ----------
def test_pool_workers_register_the_function_name_the_dispatcher_enqueues():
    import importlib

    for mod in ("intake", "divisional_secretariat", "la_permit", "uda_escalation", "conformity"):
        settings = importlib.import_module(f"src.pools.{mod}.worker").WorkerSettings
        assert [f.name for f in settings.functions] == ["process_job"], mod
        assert settings.queue_name in E.POOL_QUEUES.values()


def test_disk_mock_workspace_is_shared_between_processes(tmp_path):
    """API and pool workers are separate processes: a file written by one must be readable by another."""
    from src.workspace.mock_adapter import DiskMockWorkspace
    from src.workspace.port import EmailMessage

    api, worker = DiskMockWorkspace(str(tmp_path)), DiskMockWorkspace(str(tmp_path))
    folder = api.ensure_folder("LA/CASE-1")
    assert worker.ensure_folder("LA/CASE-1") == folder
    fid = api.put_file(folder, "plan.json", b"bytes", "application/json")
    assert worker.get_file(fid) == b"bytes"
    api.load_sheet_csv("s1", "a,b\n1,2")
    assert worker.read_sheet("s1", "A1:B2") == [["a", "b"], ["1", "2"]]
    m1 = api.send_email(EmailMessage(to="x@example.lk", subject="s", body="b", idempotency_key="k1"))
    assert worker.send_email(EmailMessage(to="x@example.lk", subject="s", body="b", idempotency_key="k1")) == m1
