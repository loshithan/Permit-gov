"""Lifecycle & admin services: INFO_REQUESTED, construction/CoC requests, renewal, appeal, RuleSet admin,
case views (role-scoped)."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import clock
from ..domain import enums as E
from ..domain import models as M
from ..domain import ruleset_engine as RE
from ..workspace.port import get_workspace
from . import rbac, slices
from .notifications import queue_notification
from .rbac import Principal
from .service import (
    _apply,
    _engine,
    _record_decision,
    _set_pool,
    audit,
    doc_dict,
    err,
    idem_check,
    idem_store,
    summary,
)

S = E.CaseState
G = E.Gate
D = E.Decision


def _own_case(p: Principal, case: M.Case, action: str) -> None:
    rbac.require_view(p, case, action)
    if p.role != E.Role.APPLICANT:
        raise rbac.deny(p, action, case.id, "applicant-only action")


def _docs_belong(s: Session, case: M.Case, ids: list[str]) -> None:
    for i in ids:
        d = s.get(M.Document, uuid.UUID(str(i)))
        if d is None or d.case_id != case.id:
            raise err(422, "INVALID_DOCUMENT", f"document {i} does not belong to this case")


# ---------------------------------------------------------------- INFO_REQUESTED round trip
def info_response(s: Session, p: Principal, case: M.Case, req: dict[str, Any]) -> dict[str, Any]:
    prev = idem_check(s, req["idempotency_key"], "info")
    if prev:
        return prev
    _own_case(p, case, "info_response")
    if case.state != S.INFO_REQUESTED:
        raise err(422, "INVALID_STATE", "no information request is open")
    _docs_belong(s, case, req.get("document_ids", []))
    before = case.state
    _apply(s, case, "INFO_RESPONDED")
    case.info_request_text = None
    _record_decision(s, case, p, G.APPLICANT_SUBMIT, D.CONFIRM, key=f"{req['idempotency_key']}:info",
                     rationale=(req.get("message") or "")[:2000] or None, rec=None, cited=[], conditions=[], state_before=before)
    s.flush()
    st = case.state  # re-dispatch the pool work that was interrupted, with a fresh idempotency tag
    tag = req["idempotency_key"]
    if st == S.ENTITLEMENT_CHECK:
        slices.enqueue_job(s, case, E.Pool.DIVISIONAL_SECRETARIAT, E.TaskType.VERIFY_STATE_ENTITLEMENT, tag=tag)
    elif st == S.UNDER_REVIEW:
        slices.enqueue_job(s, case, E.Pool.LA_PERMIT, E.TaskType.REGISTER_AND_EVALUATE_PERMIT, stage="EVALUATE", tag=tag)
    elif st == S.DECISION_PENDING:
        slices.enqueue_job(s, case, E.Pool.LA_PERMIT, E.TaskType.DRAFT_LA_DECISION, tag=tag)
    elif st == S.ESCALATED_TO_UDA:
        slices.enqueue_job(s, case, E.Pool.UDA_ESCALATION, E.TaskType.TRIAGE_AND_DRAFT_UDA_PAPER, tag=tag,
                           extra={"escalation_reasons": ["Resumed after information response"]})
    elif st == S.REGISTERED:
        from .service import _after_registration
        _after_registration(s, case)
    return idem_store(s, req["idempotency_key"], "info", summary(case))


def start_construction(s: Session, p: Principal, case: M.Case, key: str) -> dict[str, Any]:
    prev = idem_check(s, key, "construction")
    if prev:
        return prev
    _own_case(p, case, "start_construction")
    _apply(s, case, "START_CONSTRUCTION")
    audit(s, p, "CONSTRUCTION_STARTED", case)
    return idem_store(s, key, "construction", summary(case))


# ---------------------------------------------------------------- CoC request
def coc_request(s: Session, p: Principal, case: M.Case, req: dict[str, Any]) -> dict[str, Any]:
    prev = idem_check(s, req["idempotency_key"], "coc")
    if prev:
        return prev
    _own_case(p, case, "coc_request")
    if not req.get("declaration_signed"):
        raise err(422, "DECLARATION_REQUIRED", "signed completion declaration required")
    _docs_belong(s, case, req.get("as_built_document_ids", []))
    if not s.scalars(select(M.Drawing).filter_by(case_id=case.id, drawing_kind=E.DrawingKind.AS_BUILT)).first():
        raise err(422, "AS_BUILT_REQUIRED", "upload as-built drawings before requesting a CoC")
    event = "REQUEST_COC" if case.state == S.CONSTRUCTION else "RESUBMIT_COC"
    _apply(s, case, event)
    _set_pool(case, E.Pool.CONFORMITY)
    case.pending_handover = None
    s.flush()
    job = slices.enqueue_job(s, case, E.Pool.CONFORMITY, E.TaskType.COMPARE_AS_BUILT_AND_DRAFT_COC, stage="COMPARE",
                             tag=req["idempotency_key"])
    return idem_store(s, req["idempotency_key"], "coc", {"job_id": str(job.id), "target_pool": "CONFORMITY",
                                                         "status": job.status.value, **summary(case)})


# ---------------------------------------------------------------- renewal
def renewal_request(s: Session, p: Principal, case: M.Case, req: dict[str, Any]) -> dict[str, Any]:
    prev = idem_check(s, req["idempotency_key"], "renewal")
    if prev:
        return prev
    _own_case(p, case, "renewal_request")
    permit = s.scalars(select(M.Permit).filter_by(case_id=case.id)).first()
    if permit is None:
        raise err(422, "NO_PERMIT", "no permit to renew")
    _, eng = _engine(s, case)
    cfg = eng.permit_validity()
    months = int(req["requested_extension_months"])
    cap = cfg.get("max_total_extension_months")
    if cap is None:
        raise err(422, "OUTSIDE_CONFIGURATION", "extension cap not configured")
    if permit.extension_months_used + months > int(cap):
        raise err(422, "EXTENSION_CAP_EXCEEDED", f"requested extension exceeds the configured cap ({cap} months)")
    evidence = req.get("work_started_evidence_doc_ids", [])
    if cfg.get("work_started_required", True) and not evidence:
        raise err(422, "WORK_STARTED_PROOF_REQUIRED", "work-started evidence is required for renewal")
    _docs_belong(s, case, evidence)
    if case.state == S.PERMIT_EXPIRED:
        grace = int(eng.sla("renewal_grace_days", 0))
        if clock.now() > permit.valid_until + timedelta(days=grace):
            raise err(422, "GRACE_PERIOD_PASSED", "renewal grace period has passed; file a new application")
    _apply(s, case, "RENEWAL_REQUEST")
    permit.status = E.PermitStatus.RENEWAL_REQUESTED
    permit.renewal_request = {"months": months, "evidence": evidence, "requested_at": clock.now().isoformat()}
    case.pending_handover = {
        "gate_name": G.RENEWAL_DECISION.value, "agent_recommendation": "NO_AGENT_RECOMMENDATION", "confidence_score": 1.0,
        "handover_reasons": [E.HandoverReason.STATUTORY_DECISION_REQUIRED.value], "agent_action_id": None,
        "summary": f"Renewal requested: +{months} months (used {permit.extension_months_used} of {cap}). "
                   f"Evidence documents: {len(evidence)}.",
        "evidence": [{"document_id": e, "doc_type": "WORK_STARTED_EVIDENCE", "excerpt_or_finding": "applicant evidence"} for e in evidence],
        "cited_rules": [{"rule_id": "permit_validity_config", "clause": "max_total_extension_months", "status": "INFO"}],
        "ruleset_version": case.ruleset.version if case.ruleset else None}
    return idem_store(s, req["idempotency_key"], "renewal", summary(case))


# ---------------------------------------------------------------- appeal
def appeal(s: Session, p: Principal, case: M.Case, req: dict[str, Any]) -> dict[str, Any]:
    prev = idem_check(s, req["idempotency_key"], "appeal")
    if prev:
        return prev
    _own_case(p, case, "appeal")
    if case.state not in (S.REJECTED, S.DEVIATIONS_FOUND):
        raise err(422, "INVALID_STATE", "only refused cases or deviation findings can be appealed")
    _, eng = _engine(s, case)
    window = eng.sla("appeal_window_days")
    if window is None:
        raise err(422, "OUTSIDE_CONFIGURATION", "appeal window not configured")
    if case.rejected_at and clock.now() > case.rejected_at + timedelta(days=int(window)):
        raise err(422, "APPEAL_WINDOW_CLOSED", f"appeal window of {window} days has closed")
    grounds = (req.get("grounds") or "").strip()
    if len(grounds) < 10:
        raise err(422, "GROUNDS_REQUIRED", "state the grounds of appeal (at least 10 characters)")
    history = [{"gate": h.gate_name.value, "decision": h.decision.value, "officer": h.officer_name_snapshot,
                "rationale": h.rationale, "at": h.created_at.isoformat()}
               for h in s.scalars(select(M.HumanDecision).filter_by(case_id=case.id).order_by(M.HumanDecision.created_at))]
    agent = [{"agent": a.agent_name, "confidence": float(a.confidence_score or 0), "ruleset": a.ruleset_version}
             for a in s.scalars(select(M.AgentAction).filter_by(case_id=case.id).order_by(M.AgentAction.created_at))]
    _apply(s, case, "APPEAL_FILE")
    case.halt_reason = None
    case.pending_handover = {
        "gate_name": G.APPEAL_DECISION.value, "agent_recommendation": "NO_AGENT_RECOMMENDATION", "confidence_score": 1.0,
        "handover_reasons": [E.HandoverReason.APPLICANT_APPEAL_OR_DISPUTE.value, E.HandoverReason.STATUTORY_DECISION_REQUIRED.value],
        "agent_action_id": None, "summary": f"Appeal against {case.appeal_origin_state.value}. Grounds: {grounds}",
        "evidence": [{"document_id": None, "doc_type": "AUDIT_HISTORY", "excerpt_or_finding": json.dumps(history)[:4000]},
                     {"document_id": None, "doc_type": "AGENT_HISTORY", "excerpt_or_finding": json.dumps(agent)[:4000]}],
        "cited_rules": [], "ruleset_version": case.ruleset.version if case.ruleset else None}
    queue_notification(s, case, "appeal_received", {}, key_suffix=req["idempotency_key"])
    return idem_store(s, req["idempotency_key"], "appeal", summary(case))


# ---------------------------------------------------------------- views
_LA_VISIBLE_POOLS = {E.Pool.INTAKE, E.Pool.LA_PERMIT, E.Pool.UDA_ESCALATION, E.Pool.CONFORMITY, E.Pool.DIVISIONAL_SECRETARIAT}


def list_cases(s: Session, p: Principal) -> list[dict[str, Any]]:
    rows = s.scalars(select(M.Case).order_by(M.Case.created_at.desc())).all()
    return [summary(c) for c in rows if rbac.can_view_case(p, c)]


def case_detail(s: Session, p: Principal, case: M.Case) -> dict[str, Any]:
    rbac.require_view(p, case, "view_case")
    actions = s.scalars(select(M.AgentAction).filter_by(case_id=case.id).order_by(M.AgentAction.created_at)).all()
    decisions = s.scalars(select(M.HumanDecision).filter_by(case_id=case.id).order_by(M.HumanDecision.created_at)).all()
    docs = [d for d in s.scalars(select(M.Document).filter_by(case_id=case.id)) if rbac.doc_visible(p, d)]
    if p.role == E.Role.DS_LAND_OFFICER:  # statutory entitlement slice only
        actions = [a for a in actions if a.pool == E.Pool.DIVISIONAL_SECRETARIAT]
        decisions = [d for d in decisions if d.gate_name == G.DS_ENTITLEMENT]
    elif p.role == E.Role.UDA_DIRECTOR:
        actions = [a for a in actions if a.pool in (E.Pool.LA_PERMIT, E.Pool.UDA_ESCALATION)]
        decisions = [d for d in decisions if d.gate_name != G.DS_ENTITLEMENT]
    timeline: list[dict[str, Any]] = [
        {"kind": "HUMAN_DECISION", "id": str(d.id), "at": d.created_at.isoformat(), "gate": d.gate_name.value,
         "gate_name": d.gate_name.value, "decision": d.decision.value, "officer": d.officer_name_snapshot,
         "officer_name": d.officer_name_snapshot, "role": d.officer_role_snapshot, "state_after": d.state_after,
         "to_state": d.state_after, "departed_from_recommendation": d.departed_from_recommendation,
         "rationale": d.rationale} for d in decisions]
    if p.role != E.Role.APPLICANT:
        timeline += [{"kind": "AGENT_ACTION", "id": str(a.id), "at": a.created_at.isoformat(), "agent": a.agent_name,
                      "agent_name": a.agent_name, "pool": a.pool.value, "confidence": float(a.confidence_score or 0),
                      "confidence_score": float(a.confidence_score or 0), "ruleset_version": a.ruleset_version,
                      "handover": a.handover_triggered} for a in actions]
    timeline.sort(key=lambda t: t["at"])
    permit = s.scalars(select(M.Permit).filter_by(case_id=case.id)).first()
    cert = s.scalars(select(M.Certificate).filter_by(case_id=case.id)).first()
    out: dict[str, Any] = {
        **summary(case), "timeline": timeline, "documents": [doc_dict(d) for d in docs],
        "parcel": {"type": case.land_parcel.type.value, "ward_or_zone": case.land_parcel.ward_or_zone,
                   "survey_plan_no": case.land_parcel.survey_plan_no,
                   "deed_or_instrument_no": case.land_parcel.deed_or_instrument_no},
        "applicant": rbac.masked_applicant(case.applicant) if p.role != E.Role.APPLICANT else
        {"name": case.applicant.full_name, "nic_masked": case.applicant.nic_masked},
        "permit": {"permit_no": permit.permit_no, "valid_until": permit.valid_until.isoformat(), "status": permit.status.value,
                   "conditions": permit.conditions, "extension_months_used": permit.extension_months_used} if permit else None,
        "certificate": {"coc_no": cert.coc_no, "status": cert.status.value, "deviations": cert.deviations} if cert else None,
    }
    if p.role != E.Role.DS_LAND_OFFICER:
        out["clearances"] = [{"id": str(c.id), "agency_code": c.agency_code, "status": c.status.value, "channel": c.channel.value,
                              "due_at": c.due_at.isoformat() if c.due_at else None, "chase_count": c.chase_count,
                              "conditions_text": c.conditions_text}
                             for c in s.scalars(select(M.Clearance).filter_by(case_id=case.id))]
    out["inspections"] = [] if p.role == E.Role.DS_LAND_OFFICER else [
        {"id": str(i.id), "type": i.inspection_type.value, "inspection_type": i.inspection_type.value,
         "outcome": i.outcome.value,
         "scheduled_start": i.scheduled_start.isoformat() if i.scheduled_start else None,
         "checklist_template": i.checklist_template, "findings": i.officer_findings,
         "officer_findings": i.officer_findings}
        for i in s.scalars(select(M.Inspection).filter_by(case_id=case.id))]
    return out


# ---------------------------------------------------------------- clearance portal (external agency, scoped)
def portal_view(s: Session, token: str) -> dict[str, Any]:
    c = s.scalars(select(M.Clearance).filter_by(portal_token=token)).first()
    if c is None:
        raise err(404, "NOT_FOUND", "invalid link")
    case = s.get(M.Case, c.case_id)
    parcel = case.land_parcel
    return {"clearance_id": str(c.id), "case_ref": case.case_ref, "agency_code": c.agency_code, "status": c.status.value,
            "due_at": c.due_at.isoformat() if c.due_at else None,
            "site": {"ward_or_zone": parcel.ward_or_zone, "extent_perches": float(parcel.extent_perches),
                     "survey_plan_no": parcel.survey_plan_no, "lot_no": parcel.lot_no},
            "summary": (f"Ward/zone {parcel.ward_or_zone or '-'} | extent {float(parcel.extent_perches)} perches | "
                        f"survey plan {parcel.survey_plan_no} | lot {parcel.lot_no or '-'}"),
            "documents": [{"id": str(d.id), "doc_type": d.doc_type.value, "filename": d.filename}
                          for d in s.scalars(select(M.Document).filter_by(case_id=case.id))
                          if d.doc_type == E.DocType.LOCATION_SKETCH]}


def portal_response(s: Session, token: str, req: dict[str, Any]) -> dict[str, Any]:
    import base64
    import hashlib

    c = s.scalars(select(M.Clearance).filter_by(portal_token=token)).first()
    if c is None:
        raise err(404, "NOT_FOUND", "invalid link")
    case = s.get(M.Case, c.case_id)
    if req["status"] not in ("APPROVED", "CONDITIONAL", "REJECTED"):
        raise err(422, "INVALID_STATUS", "status must be APPROVED, CONDITIONAL or REJECTED")
    doc_id = None
    if req.get("content_base64"):
        data = base64.b64decode(req["content_base64"])
        ws = get_workspace()
        fid = ws.put_file(ws.ensure_folder(f"{case.authority.code}/{case.case_ref}/clearances"),
                          req.get("response_filename", "response.pdf"), data, "application/pdf")
        d = M.Document(case_id=case.id, doc_type=E.DocType.CLEARANCE_RESPONSE, filename=req.get("response_filename"),
                       drive_file_id=fid, mime_type="application/pdf", sha256=hashlib.sha256(data).hexdigest(),
                       visibility_scope=E.Visibility.LA_AND_UDA, uploaded_by=f"agency:{c.agency_code}")
        s.add(d)
        s.flush()
        doc_id = str(d.id)
    from .service import manual_clearance_response
    assert case is not None
    manual_clearance_response(s, None, case, c.id, {"status": req["status"], "conditions_text": req.get("conditions_text"),
                                                    "response_document_id": doc_id, "recorded_by_notes": "agency portal"},
                              via_portal=True)
    return {"ok": True}


# ---------------------------------------------------------------- RuleSet admin (Sheets sync -> immutable versions)
def _set_path(cfg: dict[str, Any], path: str, value: Any) -> None:
    cur = cfg
    parts = path.split(".")
    for part in parts[:-1]:
        cur = cur.setdefault(part, {})
    cur[parts[-1]] = value


def sheet_rows_to_config(rows: list[list[str]]) -> dict[str, Any]:
    """Sheet format: column A = dotted path, column B = JSON value (or plain string)."""
    cfg: dict[str, Any] = {}
    for r in rows:
        if len(r) < 2 or not str(r[0]).strip() or str(r[0]).lower() in {"path", "key"}:
            continue
        raw = str(r[1]).strip()
        try:
            val = json.loads(raw)
        except ValueError:
            val = raw
        _set_path(cfg, str(r[0]).strip(), val)
    return cfg


def _admin_authority(p: Principal, authority_id: uuid.UUID) -> None:
    if p.role != E.Role.LA_RULESET_ADMIN or p.authority_id != authority_id:
        raise rbac.deny(p, "ruleset_admin", detail="RuleSet admin of this authority only")


def list_rulesets(s: Session, p: Principal, authority_id: uuid.UUID) -> list[dict[str, Any]]:
    _admin_authority(p, authority_id)
    rows = s.scalars(select(M.RuleSet).filter_by(authority_id=authority_id).order_by(M.RuleSet.effective_from)).all()
    return [{"id": str(r.id), "authority_id": str(r.authority_id), "version": r.version, "status": r.status.value,
             "checksum": r.checksum_sha256, "checksum_sha256": r.checksum_sha256,
             "effective_from": r.effective_from.isoformat() if r.effective_from else None,
             "source_sheet_id": r.source_sheet_id, "to_confirm_count": len(RE.to_confirm_items(r.config_json))} for r in rows]


def sync_from_sheet(s: Session, p: Principal, authority_id: uuid.UUID, sheet_id: str) -> dict[str, Any]:
    _admin_authority(p, authority_id)
    rows = get_workspace().read_sheet(sheet_id, "RuleSet!A:B")
    cfg = sheet_rows_to_config(rows)
    errors = RE.validate_config(cfg)
    active = slices.active_ruleset(s, authority_id)
    n = len(s.scalars(select(M.RuleSet).filter_by(authority_id=authority_id)).all()) + 1
    rs = M.RuleSet(authority_id=authority_id, version=f"{clock.now().year}.{n}.0", status=E.RuleSetStatus.DRAFT,
                   source_sheet_id=sheet_id, config_json=cfg, checksum_sha256=RE.checksum(cfg))
    s.add(rs)
    s.flush()
    return {"draft_ruleset_id": str(rs.id), "version": rs.version, "diff": RE.diff_configs(active.config_json if active else None, cfg),
            "validation_errors": errors, "to_confirm": RE.to_confirm_items(cfg)}


def publish_ruleset(s: Session, p: Principal, ruleset_id: uuid.UUID) -> dict[str, Any]:
    rs = s.get(M.RuleSet, ruleset_id)
    if rs is None:
        raise err(404, "NOT_FOUND", "ruleset not found")
    _admin_authority(p, rs.authority_id)
    if rs.status != E.RuleSetStatus.DRAFT:
        raise err(422, "IMMUTABLE", "only DRAFT versions can be published; published versions are immutable")
    errors = RE.validate_config(rs.config_json)
    if errors:
        raise err(422, "VALIDATION_FAILED", "; ".join(errors))
    for old in s.scalars(select(M.RuleSet).filter_by(authority_id=rs.authority_id, status=E.RuleSetStatus.PUBLISHED)):
        old.status = E.RuleSetStatus.RETIRED
    rs.status, rs.effective_from, rs.published_by = E.RuleSetStatus.PUBLISHED, clock.now(), uuid.UUID(p.id)
    rs.checksum_sha256 = RE.checksum(rs.config_json)
    audit(s, p, "RULESET_PUBLISHED", None, f"{rs.version}")
    return {"id": str(rs.id), "version": rs.version, "status": rs.status.value}
