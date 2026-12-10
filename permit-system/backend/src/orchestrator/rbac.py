"""Google OAuth2 authentication + strict institutional RBAC (FR-009, Constitution III).

Every denial is written to `security_events` (SC-006 / SC-DS-002) in an independent transaction.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..config import get_settings
from ..domain import enums as E
from ..domain import models as M
from ..domain import pii


@dataclass
class Principal:
    id: str
    email: str
    name: str
    role: E.Role
    authority_id: uuid.UUID | None
    institution_type: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "email": self.email, "name": self.name, "role": self.role.value,
                "authority_id": str(self.authority_id) if self.authority_id else None,
                "institution_type": self.institution_type}


# Which roles may act at which gate, and which decisions each gate accepts.
GATE_ROLES: dict[E.Gate, set[E.Role]] = {
    E.Gate.DS_ENTITLEMENT: {E.Role.DS_LAND_OFFICER},
    E.Gate.LA_SITE_INSPECTION: {E.Role.LA_TECHNICAL_OFFICER},
    E.Gate.LA_AUTHORISED_DECISION: {E.Role.LA_AUTHORISED_OFFICER},
    E.Gate.UDA_COMMITTEE_DECISION: {E.Role.UDA_DIRECTOR},
    E.Gate.COC_INSPECTION: {E.Role.COC_INSPECTOR},
    E.Gate.APPEAL_DECISION: {E.Role.LA_AUTHORISED_OFFICER, E.Role.UDA_DIRECTOR},
    E.Gate.RENEWAL_DECISION: {E.Role.LA_AUTHORISED_OFFICER},
    E.Gate.APPLICANT_SUBMIT: {E.Role.APPLICANT},
    E.Gate.PROFESSIONAL_SIGN: {E.Role.APPLICANT},
}

# document visibility_scope -> roles that may see it
_SCOPE_ROLES: dict[E.Visibility, set[E.Role]] = {
    E.Visibility.APPLICANT_AND_ALL_ASSIGNED: set(E.Role),
    E.Visibility.DS_ONLY: {E.Role.APPLICANT, E.Role.DS_LAND_OFFICER},
    E.Visibility.LA_AND_UDA: E.LA_ROLES | {E.Role.UDA_DIRECTOR},
    E.Visibility.PUBLIC_CERTIFICATE: set(E.Role),
}


def log_denial(p: Principal | None, action: str, case_id: Any = None, detail: str = "") -> None:
    with db.session_scope() as s:
        s.add(M.SecurityEvent(actor=p.email if p else "anonymous", role=p.role.value if p else None,
                              authority_id=str(p.authority_id) if p and p.authority_id else None,
                              action=action, case_id=str(case_id) if case_id else None, detail=detail))


def deny(p: Principal | None, action: str, case_id: Any = None, detail: str = "forbidden") -> HTTPException:
    log_denial(p, action, case_id, detail)
    return HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": detail})


def can_view_case(p: Principal, case: M.Case) -> bool:
    if p.role == E.Role.APPLICANT:
        return str(case.applicant_id) == p.id
    if p.role in E.LA_ROLES:
        return case.authority_id == p.authority_id and (case.state != E.CaseState.DRAFT or bool(case.halt_reason))
    if p.role == E.Role.DS_LAND_OFFICER:
        return bool(case.entered_ds) and case.land_parcel.ds_authority_id == p.authority_id
    if p.role == E.Role.UDA_DIRECTOR:
        return bool(case.escalated_to_uda) and case.authority.uda_authority_id == p.authority_id
    return False


def require_view(p: Principal, case: M.Case, action: str) -> None:
    if not can_view_case(p, case):
        raise deny(p, action, case.id, "case outside your institutional scope")


def doc_visible(p: Principal, doc: M.Document) -> bool:
    return p.role in _SCOPE_ROLES[doc.visibility_scope]


def authority_scope_ok(p: Principal, authority_id: uuid.UUID) -> bool:
    return p.authority_id == authority_id


# ---------------- authentication ----------------
def _principal_for_email(s: Session, email: str, name: str | None = None, subject: str | None = None) -> Principal | None:
    officer = s.scalars(select(M.OfficerAccount).filter_by(email=email, active=True)).first()
    if officer:
        auth = s.get(M.Authority, officer.authority_id) if officer.authority_id else None
        return Principal(str(officer.id), officer.email, officer.full_name, officer.role, officer.authority_id,
                         auth.institution_type.value if auth else None)
    applicant = s.scalars(select(M.Applicant).filter_by(user_subject=email)).first()
    if applicant is None:
        applicant = M.Applicant(user_subject=email, full_name=name or email.split("@")[0], email=email,
                                preferred_language=E.Lang.EN)
        s.add(applicant)
        s.flush()
    return Principal(str(applicant.id), applicant.email, applicant.full_name, E.Role.APPLICANT, None, None)


def authenticate(token: str) -> Principal:
    settings = get_settings()
    with db.session_scope() as s:
        if settings.auth_mode == "dev":
            if not token.startswith("dev:"):
                raise HTTPException(401, "dev auth expects 'Bearer dev:<email>'")
            p = _principal_for_email(s, token[4:].strip().lower())
        else:
            from google.auth.transport import requests as greq
            from google.oauth2 import id_token

            try:
                info = id_token.verify_oauth2_token(token, greq.Request(), settings.google_client_id)
            except ValueError as e:
                raise HTTPException(401, f"invalid Google ID token: {e}") from e
            if not info.get("email_verified"):
                raise HTTPException(401, "email not verified")
            p = _principal_for_email(s, info["email"].lower(), info.get("name"), info.get("sub"))
        if p is None:
            raise HTTPException(401, "unknown user")
        return p


def current_principal(authorization: str | None = Header(default=None)) -> Principal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    return authenticate(authorization[7:].strip())


def require_roles(*roles: E.Role):
    def dep(p: Principal = Depends(current_principal)) -> Principal:
        if p.role not in roles:
            raise deny(p, "role_not_permitted", detail=f"role {p.role.value} not permitted")
        return p
    return dep


def masked_applicant(a: M.Applicant) -> dict[str, Any]:
    return {"id": str(a.id), "name_masked": (a.full_name[:1] + "***") if a.full_name else "",
            "nic_masked": a.nic_masked, "preferred_language": a.preferred_language.value}


def applicant_identity(a: M.Applicant) -> dict[str, Any]:
    """Full identity - ONLY for Intake & DS pools (necessary for statutory identity matching)."""
    return {"full_name": a.full_name, "nic": pii.decrypt(a.nic_encrypted)}
