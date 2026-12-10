"""INFO_REQUESTED, construction, renewal, appeal and external clearance portal routes (T046)."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from . import lifecycle, service
from .app_deps import commit_and_relay, session_dep
from .rbac import Principal, current_principal

router = APIRouter()


def _need(body: dict[str, Any], *keys: str) -> None:
    for k in keys:
        if k not in body:
            raise HTTPException(422, {"code": "VALIDATION", "message": f"{k} is required"})


@router.post("/cases/{case_id}/info-response")
def info_response(case_id: uuid.UUID, body: dict[str, Any], p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    _need(body, "idempotency_key")
    return commit_and_relay(s, lifecycle.info_response(s, p, service.get_case(s, case_id), body))


@router.post("/cases/{case_id}/start-construction")
def start_construction(case_id: uuid.UUID, body: dict[str, Any], p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    _need(body, "idempotency_key")
    return commit_and_relay(s, lifecycle.start_construction(s, p, service.get_case(s, case_id), body["idempotency_key"]))


@router.post("/cases/{case_id}/renewal-request", status_code=202)
def renewal(case_id: uuid.UUID, body: dict[str, Any], p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    _need(body, "requested_extension_months", "work_started_evidence_doc_ids", "idempotency_key")
    return commit_and_relay(s, lifecycle.renewal_request(s, p, service.get_case(s, case_id), body))


@router.post("/cases/{case_id}/appeal", status_code=202)
def appeal(case_id: uuid.UUID, body: dict[str, Any], p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    _need(body, "grounds", "idempotency_key")
    return commit_and_relay(s, lifecycle.appeal(s, p, service.get_case(s, case_id), body))


@router.get("/clearance-portal/{token}")
def portal_view(token: str, s: Session = Depends(session_dep)):
    return lifecycle.portal_view(s, token)


@router.post("/clearance-portal/{token}/response")
def portal_response(token: str, body: dict[str, Any], s: Session = Depends(session_dep)):
    _need(body, "status")
    return commit_and_relay(s, lifecycle.portal_response(s, token, body))
