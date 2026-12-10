"""RBAC-filtered `scoped_case_slice` projections + transactional-outbox job enqueueing."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import clock
from ..domain import enums as E
from ..domain import models as M
from ..domain.enums import Pool, TaskType
from ..domain.ruleset_engine import RuleSetEngine, checksum

RULESET_KEYS: dict[Pool, list[str]] = {
    Pool.INTAKE: ["checklist_matrix", "fee_formula", "zoning_setbacks", "height_coverage_limits",
                  "uda_escalation_thresholds", "confidence_thresholds", "sla_timelines_days", "signature_requirements"],
    Pool.DIVISIONAL_SECRETARIAT: ["ldo_condition_rules", "confidence_thresholds", "sla_timelines_days"],
    Pool.LA_PERMIT: ["fee_formula", "zoning_setbacks", "height_coverage_limits", "uda_escalation_thresholds",
                     "clearance_triggers", "sla_timelines_days", "confidence_thresholds", "permit_validity_config",
                     "checklist_matrix", "officer_questions"],
    Pool.UDA_ESCALATION: ["uda_escalation_thresholds", "confidence_thresholds", "sla_timelines_days",
                          "uda_knowledge_base"],
    Pool.CONFORMITY: ["coc_tolerances", "confidence_thresholds", "permit_validity_config"],
}
DS_DOC_TYPES = {E.DocType.LDO_PERMIT, E.DocType.LDO_GRANT, E.DocType.SURVEY_PLAN, E.DocType.APPLICANT_ID,
                E.DocType.DS_REGISTER_EXTRACT}


class RuleSetIntegrityError(RuntimeError):
    pass


def active_ruleset(s: Session, authority_id: uuid.UUID) -> M.RuleSet | None:
    rows = s.scalars(select(M.RuleSet).where(
        M.RuleSet.authority_id == authority_id, M.RuleSet.status == E.RuleSetStatus.PUBLISHED).order_by(
        M.RuleSet.effective_from.desc())).all()
    now = clock.now()
    for r in rows:
        if r.effective_from is None or r.effective_from <= now:
            return r
    return None


def case_ruleset(s: Session, case: M.Case) -> M.RuleSet | None:
    if case.ruleset_id:
        return s.get(M.RuleSet, case.ruleset_id)
    return active_ruleset(s, case.authority_id)


def engine_for(rs: M.RuleSet) -> RuleSetEngine:
    if checksum(rs.config_json) != rs.checksum_sha256:
        raise RuleSetIntegrityError(f"RuleSet {rs.version} checksum mismatch (tamper-evidence)")
    return RuleSetEngine(rs.config_json, rs.version)


def latest_actions(s: Session, case_id: uuid.UUID) -> dict[str, M.AgentAction]:
    out: dict[str, M.AgentAction] = {}
    rows = s.scalars(select(M.AgentAction).where(M.AgentAction.case_id == case_id).order_by(
        M.AgentAction.created_at.asc())).all()
    for a in rows:
        out[a.agent_name] = a
    return out


def _officer_email(s: Session, authority_id: uuid.UUID | None, role: E.Role) -> str | None:
    q = select(M.OfficerAccount).filter_by(role=role, active=True)
    if authority_id:
        q = q.filter_by(authority_id=authority_id)
    o = s.scalars(q.order_by(M.OfficerAccount.email)).first()
    return o.email if o else None


def prior_findings(s: Session, case: M.Case, pool: Pool) -> dict[str, Any]:
    acts = latest_actions(s, case.id)
    pf: dict[str, Any] = {}
    if pool in (Pool.LA_PERMIT, Pool.UDA_ESCALATION):
        for key, agent in (("intake", "completeness_agent"), ("registration", "registration_agent"),
                           ("regulation", "regulation_agent"), ("clearance", "clearance_agent")):
            if agent in acts:
                pf[key] = acts[agent].outputs_json
        insp = s.scalars(select(M.Inspection).filter_by(case_id=case.id, inspection_type=E.InspectionType.PRE_PERMIT_SITE)
                         .order_by(M.Inspection.scheduled_start.desc())).first()
        if insp and insp.outcome != E.InspectionOutcome.SCHEDULED:
            pf["inspection"] = {"outcome": insp.outcome.value, **(insp.officer_findings or {})}
        # DS deliberations never cross: only the fact of confirmation
        pf["entitlement_confirmed"] = bool(case.entered_ds) and case.state not in (
            E.CaseState.ENTITLEMENT_CHECK, E.CaseState.REJECTED)
        confs = [float(a.confidence_score) for n, a in acts.items()
                 if a.pool in (Pool.LA_PERMIT, Pool.INTAKE) and a.confidence_score is not None
                 # document_review_agent is advisory for the Technical Officer and must not move the decision confidence
                 and n not in ("la_permit_supervisor", "intake_supervisor", "decision_draft_agent", "document_review_agent")]
        pf["min_confidence"] = min(confs) if confs else 1.0
        if "decision_draft_agent" in acts:
            pf["la_recommendation"] = acts["decision_draft_agent"].outputs_json.get("recommendation")
    return pf


def build_slice(s: Session, case: M.Case, pool: Pool, stage: str | None = None,
                extra: dict[str, Any] | None = None) -> dict[str, Any]:
    rs = case_ruleset(s, case)
    parcel = case.land_parcel
    docs = s.scalars(select(M.Document).filter_by(case_id=case.id).order_by(M.Document.created_at)).all()
    if pool == Pool.DIVISIONAL_SECRETARIAT:
        docs = [d for d in docs if d.doc_type in DS_DOC_TYPES]
    elif pool in (Pool.LA_PERMIT, Pool.UDA_ESCALATION, Pool.CONFORMITY):
        docs = [d for d in docs if d.visibility_scope != E.Visibility.DS_ONLY]
    drawings = s.scalars(select(M.Drawing).filter_by(case_id=case.id).order_by(M.Drawing.version_no)).all()
    sl: dict[str, Any] = {
        "state": case.state.value, "stage": stage, "land_type": parcel.type.value,
        "preferred_language": case.applicant.preferred_language.value, "case_ref": case.case_ref,
        "authority_code": case.authority.code, "zone": parcel.ward_or_zone,
        "direct_uda_enforcement": case.direct_uda_enforcement,
        "parcel": {"type": parcel.type.value, "extent_perches": float(parcel.extent_perches),
                   "ward_or_zone": parcel.ward_or_zone, "survey_plan_no": parcel.survey_plan_no,
                   "lot_no": parcel.lot_no, "deed_or_instrument_no": parcel.deed_or_instrument_no},
        "document_refs": [{"document_id": str(d.id), "doc_type": d.doc_type.value, "drive_file_id": d.drive_file_id,
                           "sha256": d.sha256, "mime_type": d.mime_type,
                           "verification_status": d.verification_status.value} for d in docs],
        "drawings": [{"drawing_id": str(d.id), "kind": d.drawing_kind.value, "drive_file_id": d.drive_file_id,
                      "sha256": d.sha256, "declared_metrics": d.declared_metrics, "architect_reg_no": d.architect_reg_no,
                      "architect_signed": d.architect_signed_at is not None, "engineer_reg_no": d.engineer_reg_no,
                      "engineer_signed": d.engineer_signed_at is not None} for d in drawings],
        "ruleset_slice": rs.config_json and {k: rs.config_json[k] for k in RULESET_KEYS[pool] if k in rs.config_json},
        "prior_findings": prior_findings(s, case, pool),
    }
    if pool in (Pool.INTAKE, Pool.DIVISIONAL_SECRETARIAT):
        from .rbac import applicant_identity  # PII needed only for statutory identity matching
        sl["identity"] = applicant_identity(case.applicant)
    if pool == Pool.LA_PERMIT:
        cl = s.scalars(select(M.Clearance).filter_by(case_id=case.id)).all()
        resp_docs = {d.id: d for d in docs}
        sl["clearances"] = [{
            "clearance_id": str(c.id), "agency_code": c.agency_code, "status": c.status.value,
            "due_at": c.due_at.isoformat() if c.due_at else None, "chase_count": c.chase_count,
            "last_chased_at": c.last_chased_at.isoformat() if c.last_chased_at else None,
            "response_document_id": str(c.response_document_id) if c.response_document_id else None,
            "response_drive_file_id": resp_docs[c.response_document_id].drive_file_id if c.response_document_id in resp_docs else None,
            "conditions_text": c.conditions_text, "sla_breached": c.sla_breached} for c in cl]
        sl["technical_officer_email"] = _officer_email(s, case.authority_id, E.Role.LA_TECHNICAL_OFFICER)
    if pool == Pool.CONFORMITY:
        permit = s.scalars(select(M.Permit).filter_by(case_id=case.id)).first()
        approved = [d for d in drawings if d.drawing_kind != E.DrawingKind.AS_BUILT]
        sl["approved_metrics"] = approved[-1].declared_metrics if approved else {}
        sl["permit_conditions"] = permit.conditions if permit else []
        sl["coc_inspector_email"] = _officer_email(s, case.authority_id, E.Role.COC_INSPECTOR)
    if extra:
        sl.update(extra)
    return sl


def enqueue_job(s: Session, case: M.Case, pool: Pool, task_type: TaskType, *, stage: str | None = None,
                tag: str = "", extra: dict[str, Any] | None = None) -> M.PoolJob:
    """Transactional outbox: written in the same transaction as the state change. Idempotent on key."""
    key = f"{case.id}:{task_type.value}:{stage or '-'}:{tag or case.state_version}"
    existing = s.scalars(select(M.PoolJob).filter_by(idempotency_key=key)).first()
    if existing:
        return existing
    rs = case_ruleset(s, case)
    if rs is None:
        raise RuntimeError("no published RuleSet for authority")
    job_id = uuid.uuid4()
    payload = {
        "job_id": str(job_id), "idempotency_key": key, "case_id": str(case.id), "authority_id": str(case.authority_id),
        "ruleset_version": rs.version, "target_pool": pool.value, "task_type": task_type.value,
        "scoped_case_slice": build_slice(s, case, pool, stage, extra), "dispatched_at": clock.now().isoformat(),
    }
    job = M.PoolJob(id=job_id, case_id=case.id, target_pool=pool, task_type=task_type, idempotency_key=key,
                    payload_json=payload, status=E.JobStatus.PENDING, next_retry_at=clock.now())
    s.add(job)
    s.flush()
    return job
