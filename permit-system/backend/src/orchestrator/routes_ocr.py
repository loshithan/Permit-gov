"""Stateless OCR assistance for the Building Application form.

The applicant uploads a NIC scan / deed / survey plan while filling the form (before any case
exists); this returns the fields the OCR model could read, each with a confidence, so the portal can
auto-fill the confident ones and ask for manual entry for the rest. Nothing is stored here: the file
is uploaded again, as a case document, when the draft is saved.
"""
from __future__ import annotations

import base64
import binascii
import logging
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from ..config import get_settings
from ..domain import enums as E
from ..pools.common.extractors import Extractor, get_extractor
from ..pools.common.form_ocr import ALLOWED_MIME, FORM_FIELDS, normalise
from . import rbac
from .rbac import Principal, current_principal

log = logging.getLogger(__name__)
router = APIRouter()
MAX_OCR_BYTES = 10 * 1024 * 1024


@lru_cache(maxsize=4)
def _extractor(mode: str, model: str) -> Extractor:
    return get_extractor(mode, model)


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


@router.post("/ocr/extract")
def ocr_extract(body: dict[str, Any], p: Principal = Depends(current_principal)) -> dict[str, Any]:
    if p.role != E.Role.APPLICANT:
        raise rbac.deny(p, "ocr_extract", detail="only applicants use form OCR")
    doc_type = body.get("doc_type")
    if doc_type not in FORM_FIELDS:
        raise _err(422, "VALIDATION", f"doc_type must be one of {sorted(FORM_FIELDS)}")
    mime = str(body.get("mime_type") or "")
    if mime not in ALLOWED_MIME:
        raise _err(422, "UNSUPPORTED_TYPE", "OCR supports PDF, PNG, JPEG and WebP files")
    try:
        data = base64.b64decode(str(body.get("content_base64") or ""), validate=True)
    except (binascii.Error, ValueError) as e:
        raise _err(422, "INVALID_CONTENT", "content_base64 is not valid base64") from e
    if not data:
        raise _err(422, "INVALID_CONTENT", "file is empty")
    if len(data) > MAX_OCR_BYTES:
        raise _err(413, "TOO_LARGE", "file exceeds 10 MB for OCR")

    s = get_settings()
    try:
        ex = _extractor(s.llm_mode, s.llm_model)
        raw = ex.extract_form_fields(data, mime, doc_type)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001 - model/network/config failure: the portal falls back to manual entry
        log.exception("OCR extraction failed (%s, model=%s)", doc_type, s.llm_model)  # never log document content
        raise _err(503, "OCR_UNAVAILABLE", "automatic reading is unavailable; please enter the details manually") from e
    return normalise(doc_type, raw, getattr(ex, "model_id", "unknown"))
