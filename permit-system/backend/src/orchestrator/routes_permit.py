"""Intake, case, manual clearance, inspection & permit routes (T024)."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..domain import models as M
from . import lifecycle, service
from .app_deps import commit_and_relay, session_dep
from .rbac import Principal, current_principal

router = APIRouter()


def _need(body: dict[str, Any], *keys: str) -> None:
    for k in keys:
        if k not in body:
            raise HTTPException(422, {"code": "VALIDATION", "message": f"{k} is required"})


@router.get("/cases")
def list_cases(p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    return lifecycle.list_cases(s, p)


@router.post("/cases", status_code=201)
def create_case(body: dict[str, Any], p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    _need(body, "authority_id", "land_parcel", "preferred_language")
    out = service.create_case(s, p, body)
    return commit_and_relay(s, out)


@router.get("/cases/{case_id}")
def get_case(case_id: uuid.UUID, p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    return lifecycle.case_detail(s, p, service.get_case(s, case_id))


@router.get("/cases/{case_id}/checklist")
def get_checklist(case_id: uuid.UUID, lang: str = Query("en", pattern="^(si|ta|en)$"),
                  p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    return service.checklist(s, p, service.get_case(s, case_id), lang)


@router.post("/cases/{case_id}/documents", status_code=201)
def upload_document(case_id: uuid.UUID, body: dict[str, Any], p: Principal = Depends(current_principal),
                    s: Session = Depends(session_dep)):
    _need(body, "doc_type", "filename", "content_base64")
    return commit_and_relay(s, service.add_document(s, p, service.get_case(s, case_id), body))


@router.post("/cases/{case_id}/drawings", status_code=201)
def upload_drawing(case_id: uuid.UUID, body: dict[str, Any], p: Principal = Depends(current_principal),
                   s: Session = Depends(session_dep)):
    _need(body, "drawing_kind", "filename", "content_base64")
    return commit_and_relay(s, service.add_drawing(s, p, service.get_case(s, case_id), body))


@router.post("/cases/{case_id}/intake/run-precheck", status_code=202)
def run_precheck(case_id: uuid.UUID, body: dict[str, Any], p: Principal = Depends(current_principal),
                 s: Session = Depends(session_dep)):
    _need(body, "idempotency_key")
    return commit_and_relay(s, service.run_precheck(s, p, service.get_case(s, case_id), body["idempotency_key"]))


@router.post("/cases/{case_id}/submit")
def submit(case_id: uuid.UUID, body: dict[str, Any], p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    _need(body, "applicant_confirmed", "architect_reg_no", "architect_signed", "idempotency_key")
    return commit_and_relay(s, service.submit(s, p, service.get_case(s, case_id), body))


@router.post("/cases/{case_id}/fee-confirmation")
def fee_confirmation(case_id: uuid.UUID, p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    return commit_and_relay(s, service.confirm_fee(s, p, service.get_case(s, case_id)))


@router.post("/cases/{case_id}/clearances/{clearance_id}/manual-response")
def manual_response(case_id: uuid.UUID, clearance_id: uuid.UUID, body: dict[str, Any], p: Principal = Depends(current_principal),
                    s: Session = Depends(session_dep)):
    _need(body, "status")
    return commit_and_relay(s, service.manual_clearance_response(s, p, service.get_case(s, case_id), clearance_id, body))


@router.post("/cases/{case_id}/inspections/{inspection_id}/findings")
def findings(case_id: uuid.UUID, inspection_id: uuid.UUID, body: dict[str, Any], p: Principal = Depends(current_principal),
             s: Session = Depends(session_dep)):
    _need(body, "outcome", "idempotency_key")
    return commit_and_relay(s, service.record_findings(s, p, service.get_case(s, case_id), inspection_id, body))


@router.get("/cases/{case_id}/document-review")
def document_review(case_id: uuid.UUID, p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    return service.document_review(s, p, service.get_case(s, case_id))


@router.get("/cases/{case_id}/permit.pdf")
def permit_pdf(case_id: uuid.UUID, p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    from ..workspace.port import get_workspace
    case = service.get_case(s, case_id)
    from . import rbac
    rbac.require_view(p, case, "download_permit")
    permit = s.scalars(select(M.Permit).filter_by(case_id=case.id)).first()
    if permit is None:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "no permit issued"})
    return Response(get_workspace().get_file(permit.signed_pdf_drive_id or ""), media_type="application/pdf")
