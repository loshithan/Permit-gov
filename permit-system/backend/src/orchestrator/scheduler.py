"""Timers & sweeps (SLA clearance chase, permit expiry/reminders, PDPA retention anonymiser, outbox retry).

All jobs are idempotent: chase/reminder notifications are keyed, transitions are guarded by the state machine.
Run as ARQ cron: `arq src.orchestrator.scheduler.SchedulerSettings`.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select

from .. import clock, db
from ..domain import enums as E
from ..domain import models as M
from . import dispatcher, slices
from .notifications import queue_notification
from .state_machine import TransitionError
from .state_machine import apply as sm_apply

S = E.CaseState


def run_clearance_chase() -> int:
    """Enqueue CHASE_CLEARANCES for cases whose clearances are overdue (clearance_agent decides chase vs breach)."""
    n = 0
    with db.session_scope() as s:
        for case in s.scalars(select(M.Case).filter_by(state=S.AWAITING_CLEARANCES)):
            cl = s.scalars(select(M.Clearance).filter_by(case_id=case.id)).all()
            if any(c.status in (E.ClearanceStatus.REQUESTED, E.ClearanceStatus.CHASED) and c.due_at and c.due_at < clock.now()
                   for c in cl):
                tag = f"{clock.now().date().isoformat()}:{sum(c.chase_count for c in cl)}"
                slices.enqueue_job(s, case, E.Pool.LA_PERMIT, E.TaskType.CHASE_CLEARANCES, stage="CHASE", tag=tag)
                n += 1
    dispatcher.flush_jobs()
    return n


def run_permit_expiry() -> dict[str, int]:
    """Send configured trilingual expiry reminders and move overdue permits to PERMIT_EXPIRED."""
    out = {"reminders": 0, "expired": 0}
    now = clock.now()
    with db.session_scope() as s:
        for permit in s.scalars(select(M.Permit).filter_by(status=E.PermitStatus.ACTIVE)):
            case = s.get(M.Case, permit.case_id)
            assert case is not None
            if case.state not in (S.PERMIT_ISSUED, S.CONSTRUCTION):
                continue
            rs = slices.case_ruleset(s, case)
            assert rs is not None
            eng = slices.engine_for(rs)
            if now > permit.valid_until:
                sm_apply(s, case, "PERMIT_EXPIRE")
                permit.status = E.PermitStatus.EXPIRED
                queue_notification(s, case, "permit_expired", {"permit_no": permit.permit_no,
                                                               "valid_until": permit.valid_until.date().isoformat()},
                                   key_suffix="expired")
                out["expired"] += 1
                continue
            days_left = (permit.valid_until - now).days
            sent = list(permit.reminders_sent or [])
            crossed = [t for t in eng.sla("expiry_reminder_days", []) if days_left <= t]
            if crossed and min(crossed) not in sent:
                threshold = min(crossed)  # one reminder for the tightest threshold crossed; earlier ones are marked done
                queue_notification(s, case, "expiry_reminder", {"permit_no": permit.permit_no, "days": days_left,
                                                               "valid_until": permit.valid_until.date().isoformat()},
                                   key_suffix=f"d{threshold}")
                permit.reminders_sent = sorted(set(sent) | set(crossed))
                out["reminders"] += 1
    dispatcher.flush_jobs()
    return out


def run_retention_sweep() -> int:
    """PDPA retention: anonymise personal fields once every case of an applicant is past its configured retention.
    AgentAction / HumanDecision rows are never touched (immutable statutory trail; no applicant PII in them)."""
    now = clock.now()
    count = 0
    with db.session_scope() as s:
        for a in s.scalars(select(M.Applicant).where(M.Applicant.anonymized_at.is_(None))):
            cases = s.scalars(select(M.Case).filter_by(applicant_id=a.id)).all()
            if not cases:
                continue
            due_dates = []
            for c in cases:
                rs = slices.case_ruleset(s, c)
                pol = rs.config_json.get("retention_policy", {}) if rs else {}
                if c.state == S.REJECTED and c.rejected_at and "rejected_case_anonymize_after_days" in pol:
                    due_dates.append(c.rejected_at + timedelta(days=int(pol["rejected_case_anonymize_after_days"])))
                elif c.state in (S.COC_ISSUED, S.PERMIT_EXPIRED) and "active_case_retention_years" in pol:
                    cert = s.scalars(select(M.Certificate).filter_by(case_id=c.id)).first()
                    base = cert.issued_at if (cert and cert.issued_at) else c.updated_at
                    due_dates.append(base + timedelta(days=365 * int(pol["active_case_retention_years"])))
                else:
                    due_dates = []
                    break
            if due_dates and now >= max(due_dates):
                a.full_name, a.email, a.phone = "ANONYMISED", f"anonymised-{a.id}@invalid", None
                a.nic_encrypted = a.nic_masked = a.nic_or_passport_hash = None
                a.user_subject = f"anonymised:{a.id}"
                a.anonymized_at = now
                count += 1
    return count


def run_outbox_retry() -> int:
    dispatcher.requeue_stale()
    return dispatcher.flush_jobs()


def run_all(_ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"chase": run_clearance_chase(), "expiry": run_permit_expiry(), "retention": run_retention_sweep(),
            "outbox": run_outbox_retry()}


try:  # ARQ cron wiring (importable without Redis for tests)
    from arq import cron
    from arq.connections import RedisSettings

    from ..config import get_settings

    async def _tick(ctx: dict[str, Any]) -> dict[str, Any]:
        return run_all(ctx)

    class SchedulerSettings:
        functions = [_tick]
        cron_jobs = [cron(_tick, minute={0, 15, 30, 45})]
        redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
except ImportError:  # pragma: no cover
    pass

_ = TransitionError
