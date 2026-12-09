"""CoC request & certificate download routes (T043). Inspection findings share routes_permit's handler."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..domain import models as M
from . import lifecycle, rbac, service
from .app_deps import commit_and_relay, session_dep
from .rbac import Principal, current_principal

router = APIRouter()


@router.post("/cases/{case_id}/coc-request", status_code=202)
def coc_request(case_id: uuid.UUID, body: dict[str, Any], p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    for k in ("as_built_document_ids", "declaration_signed", "idempotency_key"):
        if k not in body:
            raise HTTPException(422, {"code": "VALIDATION", "message": f"{k} is required"})
    return commit_and_relay(s, lifecycle.coc_request(s, p, service.get_case(s, case_id), body))


@router.get("/cases/{case_id}/certificate.pdf")
def coc_pdf(case_id: uuid.UUID, p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    from ..workspace.port import get_workspace
    case = service.get_case(s, case_id)
    rbac.require_view(p, case, "download_coc")
    cert = s.scalars(select(M.Certificate).filter_by(case_id=case.id)).first()
    if cert is None or not cert.signed_pdf_drive_id:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "no CoC issued"})
    return Response(get_workspace().get_file(cert.signed_pdf_drive_id), media_type="application/pdf")
