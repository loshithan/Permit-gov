"""Orchestrator domain service: case operations, human gates, pool callbacks (FR-001..FR-012).

Rules enforced here: only humans decide (HumanDecision), pools only advise (callbacks), every
statutory transition is audited, idempotent (keys) and optimistically locked (state_version).
"""
from __future__ import annotations

import base64
import hashlib
import re
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import clock, db
from ..config import get_settings
from ..domain import enums as E
from ..domain import models as M
from ..domain import pdf as pdfgen
from ..domain import pii
from ..domain.ruleset_engine import RuleSetEngine
from ..pools.common.base_supervisor import PROHIBITED_NEXT_STATES
from ..pools.common.contracts import CallbackEnvelope
from ..workspace.port import Slot, WorkspacePort, get_workspace
from . import rbac, slices
from . import state_machine as sm
from .notifications import queue_notification
from .rbac import Principal

S = E.CaseState
D = E.Decision
G = E.Gate
H = E.HandoverReason
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


# ------------------------------------------------------------------ helpers
def get_case(s: Session, case_id: uuid.UUID | str) -> M.Case:
    try:
        cid = uuid.UUID(str(case_id))
    except ValueError as e:
        raise err(404, "NOT_FOUND", "case not found") from e
    c = s.get(M.Case, cid)
    if c is None:
        raise err(404, "NOT_FOUND", "case not found")
    return c


def audit(s: Session, p: Principal | None, action: str, case: M.Case | None = None, detail: str = "") -> None:
    s.add(M.SecurityEvent(actor=p.email if p else "system", role=p.role.value if p else None,
                          authority_id=str(p.authority_id) if p and p.authority_id else None, action=action,
                          case_id=str(case.id) if case else None, detail=detail))


def idem_check(s: Session, key: str, scope: str) -> dict[str, Any] | None:
    rec = s.get(M.IdempotencyRecord, f"{scope}:{key}")
    return rec.response_json if rec else None


def idem_store(s: Session, key: str, scope: str, resp: dict[str, Any]) -> dict[str, Any]:
    s.add(M.IdempotencyRecord(key=f"{scope}:{key}", scope=scope, response_json=resp))
    return resp


def summary(c: M.Case) -> dict[str, Any]:
    rs = c.ruleset
    return {"id": str(c.id), "case_ref": c.case_ref, "state": c.state.value, "current_pool": c.current_pool.value,
            **({"ruleset_version": rs.version} if rs else {}), "state_version": c.state_version,
            "land_type": c.land_parcel.type.value, "authority_id": str(c.authority_id),
            "fee_paid": c.fee_paid,
            "processing_fee_lkr": str(c.processing_fee_lkr) if c.processing_fee_lkr is not None else None,
            "halted": bool(c.halt_reason and not c.halt_reason.get("resolved")),
            "info_request_message": c.info_request_text,
            "created_at": c.created_at.isoformat(), "updated_at": c.updated_at.isoformat()}


def _set_pool(c: M.Case, pool: E.Pool) -> None:
    c.current_pool = pool


def _apply(s: Session, case: M.Case, event: str, expected: int | None = None, ctx: dict | None = None) -> S:
    try:
        new = sm.apply(s, case, event, expected_version=expected, ctx=ctx)
    except sm.ConflictError as e:
        raise err(409, "STATE_VERSION_CONFLICT", str(e)) from e
    except sm.TransitionError as e:
        raise err(422, "INVALID_TRANSITION", str(e)) from e
    if new in (S.REJECTED, S.DEVIATIONS_FOUND):
        case.rejected_at = clock.now()
    return new


def _engine(s: Session, case: M.Case) -> tuple[M.RuleSet, RuleSetEngine]:
    rs = slices.case_ruleset(s, case)
    if rs is None:
        raise err(422, "OUTSIDE_CONFIGURATION", "no published RuleSet for this authority")
    return rs, slices.engine_for(rs)


def _latest_metrics(s: Session, case: M.Case) -> dict[str, Any]:
    d = s.scalars(select(M.Drawing).where(M.Drawing.case_id == case.id, M.Drawing.drawing_kind != E.DrawingKind.AS_BUILT)
                  .order_by(M.Drawing.version_no.desc())).first()
    return d.declared_metrics if d else {}


def _norm(v: Any) -> str:
    return re.sub(r"\W+", "", str(v or "")).upper()


def _normalise_rec(rec: str | None) -> str | None:
    if not rec:
        return None
    return {"ESCALATE_TO_UDA": "ESCALATE"}.get(rec, rec)


# ------------------------------------------------------------------ cases, documents, drawings
def create_case(s: Session, p: Principal, req: dict[str, Any]) -> dict[str, Any]:
    if p.role != E.Role.APPLICANT:
        raise rbac.deny(p, "create_case", detail="only applicants create cases")
    authority = s.get(M.Authority, uuid.UUID(str(req["authority_id"])))
    if authority is None or authority.institution_type not in E.LOCAL_AUTHORITY_TYPES:
        raise err(422, "INVALID_AUTHORITY", "authority must be a Local Authority")
    lp = req["land_parcel"]
    ltype = E.LandType(lp["type"])
    ds_id = lp.get("ds_authority_id")
    if ltype in E.STATE_LAND:
        ds = s.get(M.Authority, uuid.UUID(str(ds_id))) if ds_id else None
        if ds is None or ds.institution_type != E.InstitutionType.DIVISIONAL_SECRETARIAT:
            raise err(422, "DS_REQUIRED", "State land needs a Divisional Secretariat authority")
    if slices.active_ruleset(s, authority.id) is None:
        raise err(422, "OUTSIDE_CONFIGURATION", "authority has no published RuleSet")
    applicant = s.get(M.Applicant, uuid.UUID(p.id))
    applicant.preferred_language = E.Lang(req["preferred_language"])
    prof = req.get("applicant") or {}
    if prof.get("full_name"):
        applicant.full_name = prof["full_name"]
    if prof.get("nic"):
        applicant.nic_encrypted, applicant.nic_masked = pii.encrypt(prof["nic"]), pii.mask_nic(prof["nic"])
        applicant.nic_or_passport_hash = pii.salted_hash(prof["nic"])
    if prof.get("phone"):
        applicant.phone = pii.encrypt(prof["phone"])
    parcel = M.LandParcel(authority_id=authority.id, ds_authority_id=uuid.UUID(str(ds_id)) if ds_id else None, type=ltype,
                          deed_or_instrument_no=lp["deed_or_instrument_no"], survey_plan_no=lp["survey_plan_no"],
                          lot_no=lp.get("lot_no"), extent_perches=Decimal(str(lp["extent_perches"])),
                          ward_or_zone=lp.get("ward_or_zone"))
    s.add(parcel)
    s.flush()
    case = M.Case(authority_id=authority.id, applicant_id=applicant.id, land_parcel_id=parcel.id,
                  state=S.DRAFT, current_pool=E.Pool.INTAKE)
    s.add(case)
    s.flush()
    case.drive_folder_id = get_workspace().ensure_folder(f"{authority.code}/DRAFT-{str(case.id)[:8]}")
    s.refresh(case)
    audit(s, p, "CASE_CREATED", case)
    return summary(case)


def _default_visibility(dt: E.DocType) -> E.Visibility:
    if dt in (E.DocType.LDO_PERMIT, E.DocType.LDO_GRANT, E.DocType.DS_REGISTER_EXTRACT):
        return E.Visibility.DS_ONLY
    if dt in (E.DocType.COMMITTEE_PAPER, E.DocType.CLEARANCE_RESPONSE):
        return E.Visibility.LA_AND_UDA
    return E.Visibility.APPLICANT_AND_ALL_ASSIGNED


_APPLICANT_UPLOAD_STATES = {S.DRAFT, S.INFO_REQUESTED, S.DEVIATIONS_FOUND, S.CONSTRUCTION, S.PERMIT_ISSUED,
                            S.PERMIT_EXPIRED, S.RENEWAL_REQUESTED, S.REJECTED, S.APPEAL, S.COC_REQUESTED}


def _decode(b64: str) -> bytes:
    try:
        data = base64.b64decode(b64, validate=True)
    except Exception as e:  # noqa: BLE001
        raise err(422, "INVALID_CONTENT", "content_base64 is not valid base64") from e
    if len(data) > MAX_UPLOAD_BYTES:
        raise err(413, "TOO_LARGE", "file exceeds 20 MB")
    return data


def add_document(s: Session, p: Principal, case: M.Case, req: dict[str, Any]) -> dict[str, Any]:
    rbac.require_view(p, case, "upload_document")
    dt = E.DocType(req["doc_type"])
    if p.role == E.Role.APPLICANT:
        if case.state not in _APPLICANT_UPLOAD_STATES:
            raise err(422, "UPLOAD_NOT_ALLOWED", f"uploads not allowed in state {case.state.value}")
        if dt in (E.DocType.DS_REGISTER_EXTRACT, E.DocType.CLEARANCE_RESPONSE, E.DocType.COMMITTEE_PAPER):
            raise rbac.deny(p, "upload_document", case.id, f"applicants cannot upload {dt.value}")
    elif p.role == E.Role.DS_LAND_OFFICER and dt not in (E.DocType.DS_REGISTER_EXTRACT, E.DocType.OTHER):
        raise rbac.deny(p, "upload_document", case.id, "DS officers may only upload DS register extracts")
    data = _decode(req["content_base64"])
    ws = get_workspace()
    mime = req.get("mime_type", "application/octet-stream")
    file_id = ws.put_file(case.drive_folder_id or ws.ensure_folder(case.authority.code), req["filename"], data, mime)
    doc = M.Document(case_id=case.id, doc_type=dt, filename=req["filename"], drive_file_id=file_id, mime_type=mime,
                     sha256=hashlib.sha256(data).hexdigest(), visibility_scope=_default_visibility(dt), uploaded_by=p.id)
    s.add(doc)
    s.flush()
    if p.role == E.Role.DS_LAND_OFFICER and dt == E.DocType.DS_REGISTER_EXTRACT and case.state == S.ENTITLEMENT_CHECK:
        # manual DS register fallback: re-run entitlement verification with the uploaded extract
        slices.enqueue_job(s, case, E.Pool.DIVISIONAL_SECRETARIAT, E.TaskType.VERIFY_STATE_ENTITLEMENT, tag=f"ledger-{doc.id}")
    return doc_dict(doc)


def doc_dict(d: M.Document) -> dict[str, Any]:
    return {"id": str(d.id), "doc_type": d.doc_type.value, "filename": d.filename, "sha256": d.sha256,
            "verification_status": d.verification_status.value, "visibility_scope": d.visibility_scope.value,
            "created_at": d.created_at.isoformat()}


def add_drawing(s: Session, p: Principal, case: M.Case, req: dict[str, Any]) -> dict[str, Any]:
    rbac.require_view(p, case, "upload_drawing")
    if p.role != E.Role.APPLICANT:
        raise rbac.deny(p, "upload_drawing", case.id, "only applicants / their professionals upload drawings")
    kind = E.DrawingKind(req["drawing_kind"])
    allowed = {S.DEVIATIONS_FOUND, S.CONSTRUCTION, S.COC_REQUESTED, S.INFO_REQUESTED} if kind == E.DrawingKind.AS_BUILT \
        else {S.DRAFT, S.INFO_REQUESTED}
    if case.state not in allowed:
        raise err(422, "UPLOAD_NOT_ALLOWED", f"{kind.value} drawings not allowed in {case.state.value}")
    data = _decode(req["content_base64"])
    ws = get_workspace()
    fid = ws.put_file(case.drive_folder_id or ws.ensure_folder(case.authority.code), req["filename"], data, "application/pdf")
    n = len(s.scalars(select(M.Drawing).filter_by(case_id=case.id, drawing_kind=kind)).all()) + 1
    now = clock.now()
    d = M.Drawing(case_id=case.id, drawing_kind=kind, version_no=n, drive_file_id=fid, sha256=hashlib.sha256(data).hexdigest(),
                  architect_reg_no=req.get("architect_reg_no"),
                  architect_signed_at=now if req.get("architect_signed") else None,
                  engineer_reg_no=req.get("engineer_reg_no"),
                  engineer_signed_at=now if req.get("engineer_signed") else None,
                  declared_metrics=req.get("declared_metrics", {}))
    s.add(d)
    s.flush()
    return {"id": str(d.id), "drawing_kind": kind.value, "version_no": n}


def checklist(s: Session, p: Principal, case: M.Case, lang: str) -> dict[str, Any]:
    rbac.require_view(p, case, "checklist")
    rs, eng = _engine(s, case)
    cl = eng.checklist(case.land_parcel.type.value, lang, case.land_parcel.ward_or_zone)
    if not cl["complete"]:
        raise err(422, "OUTSIDE_CONFIGURATION", f"checklist rules missing: {cl['missing']}")
    return {**cl, "ruleset_version": rs.version, "language": lang}


def run_precheck(s: Session, p: Principal, case: M.Case, key: str) -> dict[str, Any]:
    rbac.require_view(p, case, "run_precheck")
    if p.role != E.Role.APPLICANT or case.state != S.DRAFT:
        raise err(422, "INVALID_STATE", "pre-check runs on the applicant's DRAFT case")
    job = slices.enqueue_job(s, case, E.Pool.INTAKE, E.TaskType.RUN_INTAKE_PRECHECK, tag=key)
    return {"job_id": str(job.id), "target_pool": "INTAKE", "status": job.status.value}


# ------------------------------------------------------------------ decisions & human records
def _record_decision(s: Session, case: M.Case, p: Principal, gate: E.Gate, decision: E.Decision, *, key: str,
                     rationale: str | None, rec: str | None, cited: list[str], conditions: list[str],
                     state_before: S, action_id: uuid.UUID | None = None, departed: bool = False) -> M.HumanDecision:
    hd = M.HumanDecision(
        case_id=case.id, idempotency_key=key, gate_name=gate, officer_id=p.id, officer_name_snapshot=p.name,
        officer_role_snapshot=p.role.value, referenced_agent_action_id=action_id, agent_recommendation=rec,
        decision=decision, departed_from_recommendation=departed, rationale=rationale, cited_rules=cited,
        conditions=conditions,
        signature_attestation={"auth_provider": get_settings().auth_mode, "signed_at": clock.now().isoformat()},
        state_before=state_before.value, state_after=case.state.value)
    s.add(hd)
    s.flush()
    return hd


def _halted(case: M.Case) -> bool:
    return bool(case.halt_reason and not case.halt_reason.get("resolved"))


def gate_for(case: M.Case) -> E.Gate | None:
    if _halted(case) and case.state in _HALT_ALLOWED:
        return G.LA_AUTHORISED_DECISION
    return {S.ENTITLEMENT_CHECK: G.DS_ENTITLEMENT, S.DECISION_PENDING: G.LA_AUTHORISED_DECISION,
            S.APPROVED: G.LA_AUTHORISED_DECISION, S.ESCALATED_TO_UDA: G.UDA_COMMITTEE_DECISION,
            S.COC_INSPECTION: G.COC_INSPECTION, S.APPEAL: G.APPEAL_DECISION, S.RENEWAL_REQUESTED: G.RENEWAL_DECISION,
            S.INSPECTION: G.LA_SITE_INSPECTION}.get(case.state)


_ALLOWED: dict[S, set[D]] = {
    S.ENTITLEMENT_CHECK: {D.CONFIRM_ENTITLEMENT, D.REFUSE_ENTITLEMENT, D.REQUEST_INFO},
    S.DECISION_PENDING: {D.APPROVE, D.REJECT, D.ESCALATE, D.REQUEST_INFO},
    S.APPROVED: {D.APPROVE},
    S.ESCALATED_TO_UDA: {D.APPROVE, D.REJECT, D.REQUEST_INFO},
    S.COC_INSPECTION: {D.ISSUE_COC, D.REFUSE_COC},
    S.APPEAL: {D.APPROVE, D.REJECT},
    S.RENEWAL_REQUESTED: {D.APPROVE_RENEWAL, D.REJECT_RENEWAL},
}
_HALT_ALLOWED: dict[S, set[D]] = {
    S.DRAFT: {D.CONFIRM, D.REJECT},
    S.REGISTERED: {D.CONFIRM, D.REJECT, D.ESCALATE, D.REQUEST_INFO},
    S.UNDER_REVIEW: {D.CONFIRM, D.REJECT, D.ESCALATE, D.REQUEST_INFO},
    S.AWAITING_CLEARANCES: {D.CONFIRM, D.REJECT, D.ESCALATE},
    S.INSPECTION: {D.CONFIRM, D.REJECT, D.ESCALATE},
}


def allowed_decisions(case: M.Case) -> set[D]:
    if _halted(case) and case.state in _HALT_ALLOWED:
        return _HALT_ALLOWED[case.state]
    return _ALLOWED.get(case.state, set())


def _doc_fingerprint(s: Session, case: M.Case) -> str:
    docs = s.scalars(select(M.Document.sha256).filter_by(case_id=case.id)).all()
    return hashlib.sha256("".join(sorted(docs)).encode()).hexdigest()


def handover_view(s: Session, p: Principal, case: M.Case) -> dict[str, Any]:
    rbac.require_view(p, case, "view_handover")
    gate = gate_for(case)
    ph = case.pending_handover
    if gate is None or ph is None:
        raise err(404, "NO_HANDOVER", "no human handover is pending for this case")
    roles = rbac.GATE_ROLES[gate]
    if gate == G.APPEAL_DECISION:
        roles = {E.Role.UDA_DIRECTOR} if case.escalated_to_uda else {E.Role.LA_AUTHORISED_OFFICER}
    if p.role not in roles:
        raise rbac.deny(p, "view_handover", case.id, f"role {p.role.value} not assigned to gate {gate.value}")
    options = sorted(o.value for o in allowed_decisions(case)) if gate != G.LA_SITE_INSPECTION else ["PASSED", "ISSUES_FOUND"]
    visible = {str(d.id) for d in s.scalars(select(M.Document).filter_by(case_id=case.id)) if rbac.doc_visible(p, d)}
    evidence = [{k: v for k, v in e.items() if v is not None} for e in ph.get("evidence", [])
                if not e.get("document_id") or e["document_id"] in visible]
    return {**ph, "evidence": evidence, "case_id": str(case.id), "case_ref": case.case_ref, "state": case.state.value,
            "state_version": case.state_version, "gate_name": gate.value, "available_options": options,
            "halted": _halted(case)}


def decide(s: Session, p: Principal, case: M.Case, req: dict[str, Any]) -> dict[str, Any]:
    key = req["idempotency_key"]
    prev = idem_check(s, key, "decision")
    if prev:
        return prev
    rbac.require_view(p, case, "record_decision")
    gate = gate_for(case)
    decision = D(req["decision"])
    if gate is None or req.get("gate_name") != gate.value:
        raise err(422, "WRONG_GATE", f"case is at gate {gate.value if gate else None}, not {req.get('gate_name')}")
    allowed_roles = set(rbac.GATE_ROLES[gate])
    if gate == G.APPEAL_DECISION:
        allowed_roles = {E.Role.UDA_DIRECTOR} if case.escalated_to_uda else {E.Role.LA_AUTHORISED_OFFICER}
    if p.role not in allowed_roles:
        raise rbac.deny(p, "record_decision", case.id, f"role {p.role.value} may not decide at {gate.value}")
    if req.get("expected_state_version") != case.state_version:
        raise err(409, "STATE_VERSION_CONFLICT", f"expected {req.get('expected_state_version')}, now {case.state_version}")
    if decision not in allowed_decisions(case):
        raise err(422, "DECISION_NOT_ALLOWED", f"{decision.value} not allowed in {case.state.value}")
    ph = case.pending_handover or {}
    rec = _normalise_rec(ph.get("agent_recommendation"))
    rec = None if rec in (None, "NO_AGENT_RECOMMENDATION") else rec
    if case.state == S.APPROVED:
        rec = "APPROVE"
    departed = rec is not None and decision.value != rec
    rationale = (req.get("rationale") or "").strip()
    if (departed or decision in E.REASON_REQUIRED) and len(rationale) < 10:
        raise err(422, "RATIONALE_REQUIRED", "a written rationale of at least 10 characters is required "
                  "when departing from the agent recommendation or refusing")
    conds = req.get("conditions") or []
    before = case.state
    action_id = ph.get("agent_action_id")
    post = _handle_decision(s, p, case, decision, rationale, conds, req)
    hd = _record_decision(s, case, p, gate, decision, key=key, rationale=rationale or None, rec=rec,
                          cited=req.get("cited_rules") or [], conditions=conds, state_before=before,
                          action_id=uuid.UUID(action_id) if action_id else None, departed=departed)
    out = post(hd)
    out = out if isinstance(out, dict) else {}
    s.flush()
    s.refresh(case)
    resp = {"decision_id": str(hd.id), "new_state": case.state.value, "departed_from_recommendation": departed,
            "permit_no": out.get("permit_no"), "coc_no": out.get("coc_no"), "state_version": case.state_version}
    return idem_store(s, key, "decision", resp)


def _handle_decision(s, p, case, decision, rationale, conds, req):  # noqa: ANN001, ANN201, C901
    """Apply the human-driven transition now; return a post-hook(hd) for follow-ups needing the decision id."""
    st = case.state
    if _halted(case) and st in _HALT_ALLOWED:
        return _handle_halted(s, p, case, decision, rationale, req)
    if decision == D.REQUEST_INFO:
        _apply(s, case, "REQUEST_INFO")
        case.info_request_text = rationale or (conds[0] if conds else "additional information required")
        case.pending_handover = None
        queue_notification(s, case, "info_requested", {"message": case.info_request_text}, key_suffix=str(case.state_version))
        return lambda hd: None
    if st == S.ENTITLEMENT_CHECK:
        if decision == D.CONFIRM_ENTITLEMENT:
            _apply(s, case, "DS_CONFIRM")
            case.pending_handover = None

            def post(hd):  # noqa: ANN001, ANN202
                _apply(s, case, "ADVANCE_TO_LA")
                _enter_registered(s, case)
            return post
        _apply(s, case, "DS_REFUSE")
        case.pending_handover = None
        queue_notification(s, case, "entitlement_refused", {"reason": rationale}, key_suffix="refuse")
        return lambda hd: None
    if st == S.DECISION_PENDING:
        if decision == D.APPROVE:
            _apply(s, case, "LA_APPROVE")
            case.pending_handover = None
            return lambda hd: _issue_permit(s, case, hd, conds)
        if decision == D.REJECT:
            _apply(s, case, "LA_REJECT")
            case.pending_handover = None
            queue_notification(s, case, "case_rejected", {"reason": rationale}, key_suffix="la")
            return lambda hd: None
        _apply(s, case, "LA_ESCALATE")
        return lambda hd: _escalate(s, case, [f"Officer escalation: {rationale or 'see dossier'}"])
    if st == S.APPROVED:  # UDA-approved: LA Authorised Officer executes issuance per UDA directive
        return lambda hd: _issue_permit(s, case, hd, conds)
    if st == S.ESCALATED_TO_UDA:
        _apply(s, case, "UDA_DECIDE")
        case.uda_conditions = conds
        case.pending_handover = None

        def post_uda(hd):  # noqa: ANN001, ANN202
            if decision == D.APPROVE:
                _apply(s, case, "APPLY_UDA_APPROVAL")
                _set_pool(case, E.Pool.LA_PERMIT)
                case.pending_handover = {
                    "gate_name": G.LA_AUTHORISED_DECISION.value, "agent_recommendation": "APPROVE", "confidence_score": 1.0,
                    "handover_reasons": [H.STATUTORY_DECISION_REQUIRED.value], "agent_action_id": None,
                    "summary": "UDA approved. LA Authorised Officer to issue the permit per the UDA directive and conditions.",
                    "evidence": [], "cited_rules": [], "ruleset_version": case.ruleset.version if case.ruleset else None}
            else:
                _apply(s, case, "APPLY_UDA_REJECTION")
                queue_notification(s, case, "case_rejected", {"reason": rationale}, key_suffix="uda")
        return post_uda
    if st == S.COC_INSPECTION:
        return _handle_coc(s, case, decision)
    if st == S.APPEAL:
        if decision == D.APPROVE:
            origin = case.appeal_origin_state
            _apply(s, case, "APPEAL_UPHOLD")
            case.pending_handover = None
            if origin == S.REJECTED:
                case.halt_reason = None
                return lambda hd: slices.enqueue_job(s, case, E.Pool.LA_PERMIT, E.TaskType.REGISTER_AND_EVALUATE_PERMIT,
                                                      stage="EVALUATE")
            return lambda hd: None
        _apply(s, case, "APPEAL_DISMISS")
        case.pending_handover = None
        return lambda hd: None
    if st == S.RENEWAL_REQUESTED:
        return _handle_renewal_decision(s, case, decision)
    raise err(422, "DECISION_NOT_ALLOWED", f"{decision.value} not allowed in {st.value}")


def _handle_halted(s, p, case, decision, rationale, req):  # noqa: ANN001, ANN201
    st = case.state
    resume = (case.halt_reason or {}).get("resume", {})
    if decision == D.CONFIRM:
        if st == S.REGISTERED and req.get("fee_override_lkr") is not None:
            case.processing_fee_lkr = Decimal(str(req["fee_override_lkr"]))
        case.halt_reason = {**(case.halt_reason or {}), "resolved": True, "fingerprint": _doc_fingerprint(s, case),
                            "resolved_by": p.email}
        case.pending_handover = None

        def post(hd):  # noqa: ANN001, ANN202
            if st == S.REGISTERED:
                _after_registration(s, case)
            elif st == S.UNDER_REVIEW:
                _after_evaluation(s, case, resume.get("clearance_requests", []))
        return post
    if decision == D.REJECT:
        _apply(s, case, "HALT_REJECT")
        case.pending_handover = None
        queue_notification(s, case, "case_rejected", {"reason": rationale}, key_suffix="halt")
        return lambda hd: None
    if decision == D.ESCALATE:
        _apply(s, case, "HALT_ESCALATE")
        return lambda hd: _escalate(s, case, [f"Halted stage escalated: {rationale}"])
    _apply(s, case, "REQUEST_INFO")
    case.info_request_text = rationale
    case.pending_handover = None
    queue_notification(s, case, "info_requested", {"message": rationale}, key_suffix=str(case.state_version))
    return lambda hd: None


def _escalate(s: Session, case: M.Case, reasons: list[str]) -> None:
    case.escalated_to_uda = True
    case.halt_reason = None
    case.pending_handover = None
    _set_pool(case, E.Pool.UDA_ESCALATION)
    s.flush()
    slices.enqueue_job(s, case, E.Pool.UDA_ESCALATION, E.TaskType.TRIAGE_AND_DRAFT_UDA_PAPER,
                       extra={"escalation_reasons": reasons})


def _handle_coc(s, case, decision):  # noqa: ANN001, ANN201
    done = s.scalars(select(M.Inspection).where(M.Inspection.case_id == case.id,
                                                M.Inspection.inspection_type == E.InspectionType.COC_FINAL,
                                                M.Inspection.completed_at.is_not(None))
                     .order_by(M.Inspection.completed_at.desc())).first()
    pending = s.scalars(select(M.Inspection).filter_by(case_id=case.id, inspection_type=E.InspectionType.COC_FINAL,
                                                       outcome=E.InspectionOutcome.SCHEDULED)).first()
    insp = None if pending is not None else done  # an unrecorded re-inspection must be completed first
    if insp is None:
        raise err(422, "INSPECTION_FINDINGS_REQUIRED", "record on-site CoC inspection findings first")
    cert = s.scalars(select(M.Certificate).filter_by(case_id=case.id)).first()
    if decision == D.ISSUE_COC:
        if insp.outcome != E.InspectionOutcome.PASSED:
            raise err(422, "INSPECTION_NOT_PASSED", "cannot issue CoC: inspection recorded deviations")
        _apply(s, case, "COC_APPROVE")
        case.pending_handover = None
        return lambda hd: _issue_coc(s, case, hd, insp, cert)
    if insp.outcome != E.InspectionOutcome.DEVIATIONS_FOUND:
        raise err(422, "NO_DEVIATIONS_RECORDED", "REFUSE_COC requires recorded deviations")
    _apply(s, case, "COC_DEVIATIONS")
    case.pending_handover = None

    def post(hd):  # noqa: ANN001, ANN202
        devs = (insp.officer_findings or {}).get("deviations", [])
        c = cert or M.Certificate(case_id=case.id)
        c.status, c.deviations, c.inspection_id = E.CertStatus.REFUSED_DEVIATIONS, devs, insp.id
        s.add(c)
        lines = "\n".join(f"- {d.get('clause')}: {d.get('expected')} -> {d.get('observed')}" for d in devs)
        queue_notification(s, case, "deviation_notice", {"deviations": lines}, key_suffix=str(case.state_version))
    return post


def _handle_renewal_decision(s, case, decision):  # noqa: ANN001, ANN201
    permit = s.scalars(select(M.Permit).filter_by(case_id=case.id)).first()
    req = permit.renewal_request or {}
    if decision == D.APPROVE_RENEWAL:
        _, eng = _engine(s, case)
        months = int(req.get("months", 0))
        cap = int(eng.permit_validity().get("max_total_extension_months", 0))
        if permit.extension_months_used + months > cap:
            raise err(422, "EXTENSION_CAP_EXCEEDED", "extension exceeds configured cap")
        _apply(s, case, "RENEWAL_APPROVE")
        base = permit.valid_until if permit.valid_until >= clock.now() else clock.now()
        permit.valid_until = base + timedelta(days=30 * months)
        permit.extension_months_used += months
        permit.work_started_verified = True
        permit.status = E.PermitStatus.ACTIVE
        permit.reminders_sent = []
        case.pending_handover = None
        queue_notification(s, case, "renewal_decision", {"permit_no": permit.permit_no, "outcome": "APPROVED",
                                                         "valid_until": permit.valid_until.date().isoformat()},
                           key_suffix=str(case.state_version))
        return lambda hd: None
    _apply(s, case, "RENEWAL_REJECT")
    permit.status = E.PermitStatus.EXPIRED
    case.pending_handover = None
    queue_notification(s, case, "renewal_decision", {"permit_no": permit.permit_no, "outcome": "REFUSED",
                                                     "valid_until": permit.valid_until.date().isoformat()},
                       key_suffix=str(case.state_version))
    return lambda hd: None


# ------------------------------------------------------------------ submit gate & routing
def submit(s: Session, p: Principal, case: M.Case, req: dict[str, Any]) -> dict[str, Any]:
    prev = idem_check(s, req["idempotency_key"], "submit")
    if prev:
        return prev
    rbac.require_view(p, case, "submit")
    if p.role != E.Role.APPLICANT:
        raise rbac.deny(p, "submit", case.id, "only the applicant submits")
    if case.state != S.DRAFT:
        raise err(422, "INVALID_STATE", "case is not DRAFT")
    if not (req.get("applicant_confirmed") and req.get("architect_signed")):
        raise err(422, "SIGNATURES_REQUIRED", "applicant confirmation and architect signature are required")
    if case.halt_reason and not (case.halt_reason.get("resolved")
                                 and case.halt_reason.get("fingerprint") == _doc_fingerprint(s, case)):
        raise err(422, "HALTED_FOR_REVIEW", "document mismatch/tamper or low-confidence flags need officer review")
    rs = slices.active_ruleset(s, case.authority_id)
    if rs is None:
        raise err(422, "OUTSIDE_CONFIGURATION", "no published RuleSet")
    eng = slices.engine_for(rs)
    drawings = s.scalars(select(M.Drawing).filter_by(case_id=case.id)).all()
    arch = [d for d in drawings if d.drawing_kind == E.DrawingKind.ARCHITECTURAL and d.architect_signed_at]
    if not arch or _norm(arch[-1].architect_reg_no) != _norm(req.get("architect_reg_no")):
        raise err(422, "ARCHITECT_SIGNATURE_MISSING", "a signed architectural drawing with matching registration is required")
    metrics = _latest_metrics(s, case)
    if eng.engineer_required(metrics):
        st = [d for d in drawings if d.drawing_kind == E.DrawingKind.STRUCTURAL and d.engineer_signed_at]
        if not (req.get("engineer_signed") and req.get("engineer_reg_no") and st):
            raise err(422, "ENGINEER_SIGNATURE_REQUIRED", "RuleSet requires a Chartered Engineer signature")
    present = {d.doc_type.value for d in s.scalars(select(M.Document).filter_by(case_id=case.id))}
    required = [i["doc_type"] for i in eng.checklist(case.land_parcel.type.value, "en")["items"] if i["mandatory"]]
    missing = [t for t in required if t not in present]
    if missing:
        raise err(422, "DOCUMENTS_MISSING", f"missing mandatory documents: {', '.join(missing)}")
    case.ruleset_id = rs.id
    s.flush()
    _apply(s, case, "HUMAN_SUBMIT", ctx={"submit_ok": True})
    _record_decision(s, case, p, G.PROFESSIONAL_SIGN, D.CONFIRM, key=f"{req['idempotency_key']}:sign",
                     rationale=f"architect {req.get('architect_reg_no')}", rec=None, cited=[], conditions=[],
                     state_before=S.DRAFT)
    _record_decision(s, case, p, G.APPLICANT_SUBMIT, D.CONFIRM, key=f"{req['idempotency_key']}:submit", rationale=None,
                     rec=None, cited=[], conditions=[], state_before=S.DRAFT)
    case.halt_reason = None
    _apply(s, case, "ROUTE_AFTER_SUBMIT")
    queue_notification(s, case, "case_submitted", {"status": case.state.value}, key_suffix="submitted")
    if case.state == S.ENTITLEMENT_CHECK:
        case.entered_ds = True
        _set_pool(case, E.Pool.DIVISIONAL_SECRETARIAT)
        s.flush()
        slices.enqueue_job(s, case, E.Pool.DIVISIONAL_SECRETARIAT, E.TaskType.VERIFY_STATE_ENTITLEMENT)
    else:
        _enter_registered(s, case)
    s.flush()
    return idem_store(s, req["idempotency_key"], "submit", summary(case))


def _allocate_case_ref(s: Session, case: M.Case) -> str:
    year = clock.now().year
    seq = s.get(M.CaseRefSequence, (case.authority_id, year))
    if seq is None:
        seq = M.CaseRefSequence(authority_id=case.authority_id, year=year, last_value=0)
        s.add(seq)
    seq.last_value += 1
    return f"{case.authority.code}-{year}-{seq.last_value:06d}"


def _enter_registered(s: Session, case: M.Case) -> None:
    if not case.case_ref:
        case.case_ref = _allocate_case_ref(s, case)
    _set_pool(case, E.Pool.LA_PERMIT)
    s.flush()
    slices.enqueue_job(s, case, E.Pool.LA_PERMIT, E.TaskType.REGISTER_AND_EVALUATE_PERMIT, stage="REGISTER")


def confirm_fee(s: Session, p: Principal, case: M.Case) -> dict[str, Any]:
    rbac.require_view(p, case, "confirm_fee")
    if p.role not in (E.Role.LA_AUTHORISED_OFFICER, E.Role.LA_TECHNICAL_OFFICER):
        raise rbac.deny(p, "confirm_fee", case.id, "only Local Authority officers confirm payment")
    if case.state != S.REGISTERED:
        raise err(422, "INVALID_STATE", "fee confirmation applies to REGISTERED cases")
    case.fee_paid = True
    audit(s, p, "FEE_CONFIRMED", case, f"fee {case.processing_fee_lkr}")
    _after_registration(s, case)
    s.flush()
    s.refresh(case)
    return summary(case)


def _after_registration(s: Session, case: M.Case) -> None:
    """REGISTERED -> UNDER_REVIEW (or direct UDA route) once case_ref, fee and payment are in place."""
    if case.state != S.REGISTERED or not case.registration_done or _halted(case):
        return
    if not case.fee_paid or not case.case_ref:
        return
    if case.direct_uda_enforcement:
        _apply(s, case, "DIRECT_UDA_ROUTE")
        _escalate(s, case, ["Large development: direct UDA Enforcement routing per configured threshold"])
    else:
        _apply(s, case, "REGISTRATION_COMPLETE")
        _set_pool(case, E.Pool.LA_PERMIT)
        s.flush()
        slices.enqueue_job(s, case, E.Pool.LA_PERMIT, E.TaskType.REGISTER_AND_EVALUATE_PERMIT, stage="EVALUATE")


def _after_evaluation(s: Session, case: M.Case, requests: list[dict[str, Any]]) -> None:
    if case.state != S.UNDER_REVIEW:
        return
    _, eng = _engine(s, case)
    ws = get_workspace()
    if not requests:
        _apply(s, case, "NO_CLEARANCES_NEEDED")
        s.flush()
        slices.enqueue_job(s, case, E.Pool.LA_PERMIT, E.TaskType.PREPARE_INSPECTION)
        return
    _apply(s, case, "CLEARANCES_REQUIRED")
    due = clock.now() + timedelta(days=int(eng.sla("clearance_response", 14)))
    case.sla_due_at = due
    for r in requests:
        if s.scalars(select(M.Clearance).filter_by(case_id=case.id, agency_code=r["agency_code"],
                                                   trigger_rule_id=r["trigger_rule_id"])).first():
            continue
        c = M.Clearance(case_id=case.id, agency_code=r["agency_code"], agency_email=r.get("agency_email"),
                        trigger_rule_id=r["trigger_rule_id"], channel=E.ClearanceChannel(r["channel"]), due_at=due)
        s.add(c)
        s.flush()
        _dispatch_clearance_packet(s, case, c, ws)


def _dispatch_clearance_packet(s: Session, case: M.Case, c: M.Clearance, ws: WorkspacePort) -> None:
    """Manual-fallback dispatch: scoped site/plan extract only (no deeds / NIC) as a PDF packet by email."""
    parcel = case.land_parcel
    lines = [f"Case: {case.case_ref}", f"Agency: {c.agency_code}", f"Trigger rule: {c.trigger_rule_id}",
             f"Zone: {parcel.ward_or_zone}", f"Extent (perches): {parcel.extent_perches}", f"Survey plan: {parcel.survey_plan_no}",
             f"Lot: {parcel.lot_no}", f"Declared metrics: {_latest_metrics(s, case)}",
             "Attachments: location sketch and relevant drawing sheets only."]
    pdf, _ = pdfgen.render_certificate_pdf("Clearance request packet", c.agency_code, lines, "en",
                                           "Prepared by the Orchestrator - not a decision")
    ws.put_file(ws.ensure_folder(f"{case.authority.code}/{case.case_ref}/clearances"), f"{c.agency_code}-packet.pdf", pdf,
                "application/pdf")
    if c.agency_email:
        queue_notification(s, case, "clearance_request",
                           {"agency": c.agency_code, "portal_link": f"/clearance/{c.portal_token}",
                            "due_at": c.due_at.date().isoformat() if c.due_at else ""},
                           key_suffix=f"{c.agency_code}:{c.trigger_rule_id}", recipient=c.agency_email,
                           recipient_type="CLEARANCE_AGENCY", lang="en",
                           attachments=[(f"{c.agency_code}-packet.pdf", pdf, "application/pdf")])


def manual_clearance_response(s: Session, p: Principal | None, case: M.Case, cid: uuid.UUID, req: dict[str, Any],
                              via_portal: bool = False) -> dict[str, Any]:
    if not via_portal:
        assert p is not None
        rbac.require_view(p, case, "clearance_response")
        if p.role not in (E.Role.LA_AUTHORISED_OFFICER, E.Role.LA_TECHNICAL_OFFICER):
            raise rbac.deny(p, "clearance_response", case.id, "only LA officers record clearance responses")
    c = s.get(M.Clearance, cid)
    if c is None or c.case_id != case.id:
        raise err(404, "NOT_FOUND", "clearance not found")
    if case.state != S.AWAITING_CLEARANCES:
        raise err(422, "INVALID_STATE", "case is not awaiting clearances")
    status = E.ClearanceStatus(req["status"])
    if status in (E.ClearanceStatus.REQUESTED, E.ClearanceStatus.CHASED):
        raise err(422, "INVALID_STATUS", "unsupported clearance status")
    if status == E.ClearanceStatus.WAIVED_BY_OFFICER and (
            via_portal or p is None or p.role != E.Role.LA_AUTHORISED_OFFICER
            or len((req.get("recorded_by_notes") or "").strip()) < 10):
        raise err(422, "WAIVER_REQUIRES_AUTHORISED_OFFICER_AND_REASON", "waiver needs an Authorised Officer and written reason")
    if req.get("response_document_id"):
        doc = s.get(M.Document, uuid.UUID(str(req["response_document_id"])))
        if doc is None or doc.case_id != case.id:
            raise err(422, "INVALID_DOCUMENT", "response document does not belong to this case")
        c.response_document_id = doc.id
    c.status, c.conditions_text = status, req.get("conditions_text")
    audit(s, p, "CLEARANCE_PORTAL_RESPONSE" if via_portal else "CLEARANCE_RECORDED", case, f"{c.agency_code}={status.value}")
    s.flush()
    _check_clearances(s, case)
    return summary(case)


def _check_clearances(s: Session, case: M.Case) -> None:
    if case.state != S.AWAITING_CLEARANCES:
        return
    cl = s.scalars(select(M.Clearance).filter_by(case_id=case.id)).all()
    if any(c.status == E.ClearanceStatus.REJECTED for c in cl):
        _apply(s, case, "CLEARANCE_REJECTED_OR_TIMEOUT")
        s.flush()
        slices.enqueue_job(s, case, E.Pool.LA_PERMIT, E.TaskType.DRAFT_LA_DECISION)
    elif all(c.status in E.CLEARANCE_RESOLVED for c in cl):
        _apply(s, case, "ALL_CLEARANCES_RESOLVED")
        s.flush()
        slices.enqueue_job(s, case, E.Pool.LA_PERMIT, E.TaskType.PREPARE_INSPECTION)


# ------------------------------------------------------------------ inspections
REVIEW_ROLES = {E.Role.LA_TECHNICAL_OFFICER, E.Role.LA_AUTHORISED_OFFICER, E.Role.UDA_DIRECTOR}


def document_review(s: Session, p: Principal, case: M.Case) -> dict[str, Any]:
    """Latest document & regulation review prepared for the Technical Officer (advisory; role- and visibility-scoped)."""
    rbac.require_view(p, case, "document_review")
    if p.role not in REVIEW_ROLES:
        raise rbac.deny(p, "document_review", case.id, f"role {p.role.value} may not view the document review")
    act = slices.latest_actions(s, case.id).get("document_review_agent")
    if act is None:
        raise err(404, "NO_REVIEW", "no document review has been prepared for this case yet")
    visible = {str(d.id) for d in s.scalars(select(M.Document).filter_by(case_id=case.id)) if rbac.doc_visible(p, d)}
    out = act.outputs_json or {}
    questions = [{**q, "document_evidence": [e for e in q.get("document_evidence", []) if e.get("document_id") in visible]}
                 for q in out.get("questions", [])]
    insp = s.scalars(select(M.Inspection).filter_by(case_id=case.id, inspection_type=E.InspectionType.PRE_PERMIT_SITE)
                     .order_by(M.Inspection.scheduled_start.desc())).first()
    return {"case_id": str(case.id), "generated_at": act.created_at.isoformat(), "model_id": act.model_id,
            "ruleset_version": act.ruleset_version, "question_source": out.get("question_source"),
            "confidence": float(act.confidence_score) if act.confidence_score is not None else None,
            "counts": out.get("counts", {}), "questions": questions,
            "officer_reviews": ((insp.officer_findings or {}).get("question_reviews", []) if insp else [])}


def _question_reviews(raw: Any) -> list[dict[str, Any]]:
    """The officer's confirm / override per review question. Overriding the system's answer needs a reason."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise err(422, "VALIDATION", "question_reviews must be a list")
    out = []
    for r in raw:
        if not isinstance(r, dict) or not isinstance(r.get("question_id"), str) or not isinstance(r.get("agrees"), bool):
            raise err(422, "VALIDATION", "each question review needs question_id and agrees (true/false)")
        note = str(r.get("note") or "").strip()
        if not r["agrees"] and len(note) < 10:
            raise err(422, "RATIONALE_REQUIRED",
                      f"a note of at least 10 characters is required when overriding the answer to {r['question_id']}")
        out.append({"question_id": r["question_id"], "agrees": r["agrees"], "note": note})
    return out


def record_findings(s: Session, p: Principal, case: M.Case, inspection_id: uuid.UUID, req: dict[str, Any]) -> dict[str, Any]:
    prev = idem_check(s, req["idempotency_key"], "findings")
    if prev:
        return prev
    rbac.require_view(p, case, "inspection_findings")
    insp = s.get(M.Inspection, inspection_id)
    if insp is None or insp.case_id != case.id:
        raise err(404, "NOT_FOUND", "inspection not found")
    outcome = E.InspectionOutcome(req["outcome"])
    pre = insp.inspection_type == E.InspectionType.PRE_PERMIT_SITE
    role_ok = E.Role.LA_TECHNICAL_OFFICER if pre else E.Role.COC_INSPECTOR
    if p.role != role_ok:
        raise rbac.deny(p, "inspection_findings", case.id, f"role {p.role.value} cannot record this inspection")
    need_state = S.INSPECTION if pre else S.COC_INSPECTION
    if case.state != need_state:
        raise err(422, "INVALID_STATE", f"case must be {need_state.value}")
    if insp.outcome != E.InspectionOutcome.SCHEDULED:
        raise err(422, "ALREADY_RECORDED", "findings already recorded for this inspection")
    ok_outcomes = {E.InspectionOutcome.PASSED, E.InspectionOutcome.ISSUES_FOUND} if pre else \
        {E.InspectionOutcome.PASSED, E.InspectionOutcome.DEVIATIONS_FOUND}
    if outcome not in ok_outcomes:
        raise err(422, "INVALID_OUTCOME", f"outcome {outcome.value} not valid for this inspection")
    notes = (req.get("notes") or "").strip()
    if outcome != E.InspectionOutcome.PASSED and len(notes) < 10:
        raise err(422, "RATIONALE_REQUIRED", "notes of at least 10 characters are required when issues/deviations are found")
    if outcome == E.InspectionOutcome.DEVIATIONS_FOUND and not req.get("deviations"):
        raise err(422, "DEVIATIONS_REQUIRED", "list the deviations")
    reviews = _question_reviews(req.get("question_reviews"))
    insp.officer_findings = {"checklist_results": req.get("checklist_results", {}),
                             "photo_document_ids": req.get("photo_document_ids", []),
                             "deviations": req.get("deviations", []), "notes": notes, "question_reviews": reviews}
    insp.outcome, insp.completed_at, insp.officer_id = outcome, clock.now(), uuid.UUID(p.id)
    if pre:
        before = case.state
        _apply(s, case, "INSPECTION_RECORDED")
        case.pending_handover = None
        _record_decision(s, case, p, G.LA_SITE_INSPECTION,
                         D.PASS_INSPECTION if outcome == E.InspectionOutcome.PASSED else D.FAIL_INSPECTION,
                         key=f"{req['idempotency_key']}:insp", rationale=notes or None, rec=None, cited=[], conditions=[],
                         state_before=before)
        _set_pool(case, E.Pool.LA_PERMIT)
        s.flush()
        slices.enqueue_job(s, case, E.Pool.LA_PERMIT, E.TaskType.DRAFT_LA_DECISION)
    else:
        cert = s.scalars(select(M.Certificate).filter_by(case_id=case.id)).first() or M.Certificate(case_id=case.id)
        cert.deviations, cert.inspection_id = req.get("deviations", []), insp.id
        s.add(cert)
        s.flush()
        slices.enqueue_job(s, case, E.Pool.CONFORMITY, E.TaskType.COMPARE_AS_BUILT_AND_DRAFT_COC,
                           stage="DRAFT_CERTIFICATE", tag=req["idempotency_key"],
                           extra={"inspector_deviations": req.get("deviations", [])})
    s.flush()
    return idem_store(s, req["idempotency_key"], "findings", summary(case))


# ------------------------------------------------------------------ permit / CoC issuance (post human decision)
def _issue_permit(s: Session, case: M.Case, hd: M.HumanDecision, extra_conditions: list[str]) -> dict[str, Any]:
    _, eng = _engine(s, case)
    ws = get_workspace()
    now = clock.now()
    days = int(eng.permit_validity().get("base_validity_days", 0))
    if days <= 0:
        raise err(422, "OUTSIDE_CONFIGURATION", "permit validity not configured in RuleSet")
    clearance_conds = [c.conditions_text for c in s.scalars(select(M.Clearance).filter_by(case_id=case.id)) if c.conditions_text]
    conditions = [*(extra_conditions or []), *(case.uda_conditions or []), *clearance_conds]
    permit_no = f"PRM-{case.case_ref}"
    valid_until = now + timedelta(days=days)
    lines = [f"Case: {case.case_ref}", f"Applicant: {case.applicant.full_name}", f"Authority: {case.authority.name_en}",
             f"Issued: {now.date().isoformat()}  Valid until: {valid_until.date().isoformat()}",
             f"RuleSet: {case.ruleset.version if case.ruleset else '?'}", "Conditions:", *[f" - {c}" for c in conditions],
             f"Signed by: {hd.officer_name_snapshot} ({hd.officer_role_snapshot})"]
    lang = case.applicant.preferred_language.value
    pdf, sha = pdfgen.render_certificate_pdf("Development Permit", permit_no, lines, lang,
                                             "Issued following a recorded human decision")
    fid = ws.put_file(ws.ensure_folder(f"{case.authority.code}/{case.case_ref}/permits"), f"{permit_no}.pdf", pdf, "application/pdf")
    s.add(M.Permit(case_id=case.id, permit_no=permit_no, issued_by_decision_id=hd.id, conditions=conditions, issued_at=now,
                   valid_until=valid_until, signed_pdf_drive_id=fid, pdf_sha256=sha))
    s.add(M.Document(case_id=case.id, doc_type=E.DocType.OTHER, filename=f"{permit_no}.pdf", drive_file_id=fid,
                     mime_type="application/pdf", sha256=sha, visibility_scope=E.Visibility.PUBLIC_CERTIFICATE,
                     verification_status=E.Verification.VERIFIED))
    s.flush()
    if case.state != S.APPROVED:
        raise err(422, "INVALID_STATE", "permit can only be issued from APPROVED")
    _apply(s, case, "ISSUE_PERMIT")
    case.pending_handover = None
    queue_notification(s, case, "permit_issued", {"permit_no": permit_no, "valid_until": valid_until.date().isoformat()},
                       key_suffix="issued", attachments=[(f"{permit_no}.pdf", pdf, "application/pdf")])
    return {"permit_no": permit_no}


def _issue_coc(s: Session, case: M.Case, hd: M.HumanDecision, insp: M.Inspection, cert: M.Certificate | None) -> dict[str, Any]:
    ws = get_workspace()
    coc_no = f"COC-{case.case_ref}"
    lines = [f"Case: {case.case_ref}", f"Authority: {case.authority.name_en}", f"Inspection: {insp.completed_at}",
             f"Issued by: {hd.officer_name_snapshot} ({hd.officer_role_snapshot})"]
    pdf, sha = pdfgen.render_certificate_pdf("Certificate of Conformity", coc_no, lines, case.applicant.preferred_language.value,
                                             "Issued following on-site verification by a human CoC Inspector")
    fid = ws.put_file(ws.ensure_folder(f"{case.authority.code}/{case.case_ref}/coc"), f"{coc_no}.pdf", pdf, "application/pdf")
    c = cert or M.Certificate(case_id=case.id)
    c.coc_no, c.inspection_id, c.issued_by_decision_id, c.status = coc_no, insp.id, hd.id, E.CertStatus.ISSUED
    c.deviations, c.issued_at, c.signed_pdf_drive_id, c.pdf_sha256 = [], clock.now(), fid, sha
    s.add(c)
    permit = s.scalars(select(M.Permit).filter_by(case_id=case.id)).first()
    if permit:
        permit.status = E.PermitStatus.SUPERSEDED_BY_COC
    s.add(M.Document(case_id=case.id, doc_type=E.DocType.OTHER, filename=f"{coc_no}.pdf", drive_file_id=fid,
                     mime_type="application/pdf", sha256=sha, visibility_scope=E.Visibility.PUBLIC_CERTIFICATE,
                     verification_status=E.Verification.VERIFIED))
    queue_notification(s, case, "coc_issued", {"coc_no": coc_no}, key_suffix="issued",
                       attachments=[(f"{coc_no}.pdf", pdf, "application/pdf")])
    return {"coc_no": coc_no}


# ------------------------------------------------------------------ pool callbacks
_FORBIDDEN_FOR_AGENTS = {st.value for st in PROHIBITED_NEXT_STATES}


def _action_rows(s: Session, case: M.Case, env: CallbackEnvelope, rs: M.RuleSet | None) -> uuid.UUID | None:
    last: uuid.UUID | None = None
    for a in env.agent_actions:
        key = f"{env.idempotency_key}:{a.agent_name}"
        existing = s.scalars(select(M.AgentAction).filter_by(idempotency_key=key)).first()
        if existing:
            last = existing.id
            continue
        row = M.AgentAction(
            case_id=case.id, idempotency_key=key, pool=env.pool, agent_name=a.agent_name, agent_version=a.agent_version,
            model_id=a.model_id, ruleset_id=rs.id if rs else None, ruleset_version=env.ruleset_version, inputs_json=a.inputs,
            outputs_json=a.outputs, citations=[c.model_dump(exclude_none=True) for c in a.citations],
            confidence_score=Decimal(str(round(a.confidence_score, 3))),
            handover_triggered=env.handover_required, handover_reason=",".join(h.value for h in env.handover_reasons) or None)
        s.add(row)
        s.flush()
        last = row.id
    return last


class _CB:
    def __init__(self, s, case, env, outs, reasons, handover, job):  # noqa: ANN001
        self.s, self.case, self.env, self.outs, self.reasons, self.handover, self.job = s, case, env, outs, reasons, handover, job

    @property
    def halting(self) -> bool:
        return any(r not in (H.STATUTORY_DECISION_REQUIRED, H.SITE_INSPECTION_REQUIRED) for r in self.reasons)


def apply_callback(env: CallbackEnvelope) -> dict[str, Any]:
    """Persist a pool result idempotently and advance the case (never to a human-gated outcome)."""
    with db.session_scope() as s:
        job = s.scalars(select(M.PoolJob).filter_by(idempotency_key=env.idempotency_key)).first()
        if job is None or str(job.case_id) != env.case_id or job.target_pool != env.pool:
            raise err(404, "UNKNOWN_JOB", "callback does not match a dispatched job")
        if job.status == E.JobStatus.COMPLETED:
            return {"status": "duplicate"}
        if env.next_suggested_state in _FORBIDDEN_FOR_AGENTS:
            raise err(422, "PROHIBITED_AGENT_ACTION", f"agents may not suggest {env.next_suggested_state}")
        case = get_case(s, env.case_id)
        rs, eng = _engine(s, case)
        reasons = list(env.handover_reasons)  # server-side re-verification of confidence thresholds
        for a in env.agent_actions:
            if a.agent_name.endswith("_agent") and a.confidence_score < eng.confidence_threshold(a.agent_name) \
                    and H.CONFIDENCE_BELOW_THRESHOLD not in reasons:
                reasons.append(H.CONFIDENCE_BELOW_THRESHOLD)
        action_id = _action_rows(s, case, env, rs)
        expected_state = job.payload_json["scoped_case_slice"]["state"]
        job.status = E.JobStatus.COMPLETED
        if case.state.value != expected_state:  # case moved on (e.g. officer acted): keep audit only
            return {"status": "stale", "state": case.state.value}
        outs = {a.agent_name: a.outputs for a in env.agent_actions}
        pkg = env.handover_package
        handover = {"gate_name": pkg.gate_name, "summary": pkg.summary, "evidence": pkg.evidence, "cited_rules": pkg.cited_rules,
                    "agent_recommendation": env.recommendation or "NO_AGENT_RECOMMENDATION",
                    "confidence_score": env.aggregate_confidence, "handover_reasons": [r.value for r in reasons],
                    "agent_action_id": str(action_id) if action_id else None, "ruleset_version": rs.version}
        ctx = _CB(s, case, env, outs, reasons, handover, job)
        handler = {
            E.TaskType.RUN_INTAKE_PRECHECK: _cb_precheck, E.TaskType.GENERATE_CHECKLIST: lambda c: None,
            E.TaskType.VERIFY_STATE_ENTITLEMENT: _cb_ds, E.TaskType.REGISTER_AND_EVALUATE_PERMIT: _cb_la_register_eval,
            E.TaskType.CHASE_CLEARANCES: _cb_chase, E.TaskType.PREPARE_INSPECTION: _cb_prepare_inspection,
            E.TaskType.DRAFT_LA_DECISION: _cb_draft_decision, E.TaskType.TRIAGE_AND_DRAFT_UDA_PAPER: _cb_uda,
            E.TaskType.COMPARE_AS_BUILT_AND_DRAFT_COC: _cb_coc,
        }[job.task_type]
        handler(ctx)
        return {"status": "applied", "state": case.state.value}


def _halt(c: _CB, resume: dict[str, Any] | None = None) -> None:
    c.case.halt_reason = {"reasons": [r.value for r in c.reasons], "stage": c.env.stage or c.job.task_type.value,
                          "resolved": False, "resume": resume or {}}
    c.case.pending_handover = {**c.handover, "gate_name": G.LA_AUTHORISED_DECISION.value,
                               "agent_recommendation": "NO_AGENT_RECOMMENDATION"}
    _set_pool(c.case, E.Pool.HUMAN_GATE)


def _cb_precheck(c: _CB) -> None:
    case, s = c.case, c.s
    comp, plan = c.outs.get("completeness_agent", {}), c.outs.get("plan_precheck_agent", {})
    statuses = {d["document_id"]: d["status"] for d in comp.get("documents", [])}
    for d in s.scalars(select(M.Document).filter_by(case_id=case.id)):
        if str(d.id) in statuses:
            d.verification_status = {"VERIFIED": E.Verification.VERIFIED, "TAMPER_SUSPECTED": E.Verification.TAMPER_SUSPECTED,
                                     "MISMATCH": E.Verification.MISMATCH}.get(statuses[str(d.id)], E.Verification.PENDING)
    for dr in s.scalars(select(M.Drawing).filter_by(case_id=case.id)):
        dr.precheck_findings = [f for f in plan.get("findings", []) if f.get("drawing_id") == str(dr.id)]
    case.direct_uda_enforcement = bool(plan.get("direct_uda_enforcement"))
    fp = _doc_fingerprint(s, case)
    already_ok = bool(case.halt_reason and case.halt_reason.get("resolved") and case.halt_reason.get("fingerprint") == fp)
    if c.halting:
        if already_ok:
            return  # officer already verified this exact document set
        _halt(c)
        case.halt_reason["fingerprint"] = fp
    elif not already_ok:
        case.halt_reason, case.pending_handover = None, None


def _cb_ds(c: _CB) -> None:
    c.case.pending_handover = {**c.handover, "gate_name": G.DS_ENTITLEMENT.value}
    _set_pool(c.case, E.Pool.HUMAN_GATE)


def _cb_la_register_eval(c: _CB) -> None:
    case, s = c.case, c.s
    if c.env.stage == "REGISTER":
        o = c.outs["registration_agent"]
        case.drive_folder_id = o.get("drive_folder_id") or case.drive_folder_id
        case.direct_uda_enforcement = bool(o.get("direct_uda_enforcement")) or case.direct_uda_enforcement
        case.registration_done = True
        if o.get("fee_lkr") is not None:
            case.processing_fee_lkr = Decimal(o["fee_lkr"])
            queue_notification(s, case, "fee_notice", {"amount": o["fee_lkr"], "currency": o.get("currency", "LKR"),
                                                       "ruleset_version": c.env.ruleset_version}, key_suffix="fee")
        if c.halting:
            _halt(c)
            return
        _after_registration(s, case)
        return
    clr = c.outs["clearance_agent"]
    if c.halting:
        _halt(c, {"clearance_requests": clr.get("clearance_requests", [])})
        return
    _after_evaluation(s, case, clr.get("clearance_requests", []))


def _cb_chase(c: _CB) -> None:
    case, s = c.case, c.s
    if case.state != S.AWAITING_CLEARANCES:
        return
    o = c.outs["clearance_agent"]
    now = clock.now()
    for cid in o.get("chase", []):
        cl = s.get(M.Clearance, uuid.UUID(cid))
        cl.chase_count += 1
        cl.last_chased_at, cl.status = now, E.ClearanceStatus.CHASED
        if cl.agency_email:
            queue_notification(s, case, "clearance_chase", {"agency": cl.agency_code, "n": cl.chase_count,
                                                            "portal_link": f"/clearance/{cl.portal_token}"},
                               key_suffix=f"{cl.agency_code}:{cl.chase_count}", recipient=cl.agency_email,
                               recipient_type="CLEARANCE_AGENCY", lang="en")
    breached = o.get("sla_breached", [])
    for cid in breached:
        s.get(M.Clearance, uuid.UUID(cid)).sla_breached = True
    if breached:
        s.flush()
        _apply(s, case, "CLEARANCE_REJECTED_OR_TIMEOUT")
        s.flush()
        slices.enqueue_job(s, case, E.Pool.LA_PERMIT, E.TaskType.DRAFT_LA_DECISION)


def _cb_prepare_inspection(c: _CB) -> None:
    case, s = c.case, c.s
    o = c.outs["inspection_agent"]
    ws = get_workspace()
    if s.scalars(select(M.Inspection).filter_by(case_id=case.id, inspection_type=E.InspectionType.PRE_PERMIT_SITE,
                                                outcome=E.InspectionOutcome.SCHEDULED)).first() is None:
        officer = s.scalars(select(M.OfficerAccount).filter_by(role=E.Role.LA_TECHNICAL_OFFICER, authority_id=case.authority_id,
                                                               active=True)).first()
        slot = o["proposed_slots"][0]
        start, end = datetime.fromisoformat(slot["start"]), datetime.fromisoformat(slot["end"])
        eid = ws.book_slot(officer.email if officer else "tech@example.invalid", Slot(start, end),
                           f"Site inspection {case.case_ref}", "Technical Officer pre-permit inspection")
        s.add(M.Inspection(case_id=case.id, inspection_type=E.InspectionType.PRE_PERMIT_SITE,
                           officer_id=officer.id if officer else None, calendar_event_id=eid, scheduled_start=start,
                           scheduled_end=end, checklist_template={"items": o["checklist"]}))
    case.pending_handover = {**c.handover, "gate_name": G.LA_SITE_INSPECTION.value}
    _set_pool(case, E.Pool.HUMAN_GATE)


def _cb_draft_decision(c: _CB) -> None:
    c.case.pending_handover = {**c.handover, "gate_name": G.LA_AUTHORISED_DECISION.value}
    _set_pool(c.case, E.Pool.HUMAN_GATE)


def _cb_uda(c: _CB) -> None:
    case, s = c.case, c.s
    o = c.outs["committee_paper_agent"]
    s.add(M.Document(case_id=case.id, doc_type=E.DocType.COMMITTEE_PAPER, filename="committee-paper-DRAFT",
                     docs_doc_id=o["draft_doc_id"], sha256=hashlib.sha256(o["draft_doc_id"].encode()).hexdigest(),
                     visibility_scope=E.Visibility.LA_AND_UDA, verification_status=E.Verification.PENDING))
    case.pending_handover = {**c.handover, "gate_name": G.UDA_COMMITTEE_DECISION.value}
    _set_pool(case, E.Pool.HUMAN_GATE)


def _cb_coc(c: _CB) -> None:
    case, s = c.case, c.s
    if c.env.stage == "DRAFT_CERTIFICATE":
        cert = s.scalars(select(M.Certificate).filter_by(case_id=case.id)).first()
        if cert:
            cert.draft_doc_id = c.outs["certificate_draft_agent"]["draft_doc_id"]
        if case.pending_handover:
            case.pending_handover = {**case.pending_handover, "agent_recommendation": c.env.recommendation,
                                     "summary": c.handover["summary"], "agent_action_id": c.handover["agent_action_id"]}
        return
    o = c.outs["as_built_comparison_agent"]
    if case.state != S.COC_REQUESTED:
        return
    ws = get_workspace()
    officer = s.scalars(select(M.OfficerAccount).filter_by(role=E.Role.COC_INSPECTOR, authority_id=case.authority_id,
                                                           active=True)).first()
    if o.get("proposed_slots"):
        start, end = (datetime.fromisoformat(o["proposed_slots"][0][k]) for k in ("start", "end"))
        eid = ws.book_slot(officer.email if officer else "coc@example.invalid", Slot(start, end),
                           f"CoC inspection {case.case_ref}", "On-site Certificate of Conformity inspection")
        s.add(M.Inspection(case_id=case.id, inspection_type=E.InspectionType.COC_FINAL,
                           officer_id=officer.id if officer else None, calendar_event_id=eid, scheduled_start=start,
                           scheduled_end=end,
                           checklist_template={"variance": o.get("variance", []), "deviations": o.get("deviations", [])}))
    _apply(s, case, "AS_BUILT_SCREENED")
    case.pending_handover = {**c.handover, "gate_name": G.COC_INSPECTION.value}
    _set_pool(case, E.Pool.HUMAN_GATE)
