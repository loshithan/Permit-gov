"""RuleSet admin: Google Sheets sync -> validated, immutable, checksummed versions."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from . import lifecycle
from .app_deps import commit_and_relay, session_dep
from .rbac import Principal, current_principal

router = APIRouter()


@router.get("/admin/rulesets")
def list_rulesets(authority_id: uuid.UUID, p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    return lifecycle.list_rulesets(s, p, authority_id)


@router.post("/admin/rulesets/sync")
def sync(body: dict[str, Any], p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    if "authority_id" not in body or "sheet_id" not in body:
        raise HTTPException(422, {"code": "VALIDATION", "message": "authority_id and sheet_id are required"})
    return commit_and_relay(s, lifecycle.sync_from_sheet(s, p, uuid.UUID(str(body["authority_id"])), body["sheet_id"]))


@router.post("/admin/rulesets/{ruleset_id}/publish")
def publish(ruleset_id: uuid.UUID, p: Principal = Depends(current_principal), s: Session = Depends(session_dep)):
    return commit_and_relay(s, lifecycle.publish_ruleset(s, p, ruleset_id))
