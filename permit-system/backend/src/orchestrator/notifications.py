"""Idempotent trilingual notification outbox (Notification table + WorkspacePort Gmail)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import clock, db
from ..domain import enums as E
from ..domain import models as M
from ..domain import pii
from ..locales import renderer
from ..workspace.port import EmailMessage, WorkspacePort


def queue_notification(s: Session, case: M.Case, template_key: str, params: dict[str, Any], *,
                       key_suffix: str = "", recipient: str | None = None, recipient_type: str = "APPLICANT",
                       lang: str | None = None, attachments: list[tuple[str, bytes, str]] | None = None
                       ) -> M.Notification:
    """Insert a QUEUED notification (same transaction as the state change). Returns the existing row on replay."""
    key = f"notif:{case.id}:{template_key}:{key_suffix}"
    existing = s.scalars(select(M.Notification).filter_by(idempotency_key=key)).first()
    if existing:
        return existing
    lang_v = lang or case.applicant.preferred_language.value
    subject, body = renderer.render(template_key, lang_v, {"case_ref": case.case_ref or str(case.id)[:8], **params})
    n = M.Notification(case_id=case.id, recipient_type=recipient_type,
                       recipient_address=recipient or case.applicant.email, channel="GMAIL",
                       language=E.Lang(lang_v), template_key=template_key, subject=subject, body_rendered=body,
                       idempotency_key=key)
    s.add(n)
    s.flush()
    if attachments:
        _ATTACH[n.idempotency_key] = attachments
    return n


_ATTACH: dict[str, list[tuple[str, bytes, str]]] = {}


def flush_notifications(ws: WorkspacePort, limit: int = 200) -> int:
    """Send QUEUED/FAILED notifications. Safe to retry: Gmail send is keyed by idempotency_key."""
    sent = 0
    with db.session_scope() as s:
        rows = s.scalars(select(M.Notification).where(
            M.Notification.status.in_([E.NotifStatus.QUEUED, E.NotifStatus.FAILED])).limit(limit)).all()
        for n in rows:
            try:
                mid = ws.send_email(EmailMessage(n.recipient_address, n.subject, n.body_rendered,
                                                 _ATTACH.pop(n.idempotency_key, []), n.idempotency_key))
                n.status, n.gmail_message_id, n.sent_at = E.NotifStatus.SENT, mid, clock.now()
                sent += 1
            except Exception:  # noqa: BLE001 - external outage must not stall the state machine
                n.status = E.NotifStatus.FAILED
    return sent


def applicant_phone(a: M.Applicant) -> str | None:
    return pii.decrypt(a.phone)
