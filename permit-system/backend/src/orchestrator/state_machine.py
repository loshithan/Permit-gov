"""Central Orchestrator state machine (FR-001, FR-002). Only this module mutates Case.state.

Transitions are data (TABLE), guarded, optimistically locked (`state_version`), and every
change is persisted inside the caller's transaction together with outbox rows.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from .. import clock
from ..domain import enums as E
from ..domain import models as M

S = E.CaseState


class TransitionError(Exception):
    """Invalid transition or failed guard (HTTP 422)."""


class ConflictError(Exception):
    """Stale expected_state_version (HTTP 409)."""


@dataclass(frozen=True)
class Transition:
    source: S
    event: str
    target: S | str  # str starts with '@' => dynamic target resolved by resolve_target()
    owner: str
    guard: str | None = None


Guard = Callable[[M.Case, dict[str, Any]], bool]


def _state_land(c: M.Case, ctx: dict[str, Any]) -> bool:
    return c.land_parcel.type in E.STATE_LAND


def _private(c: M.Case, ctx: dict[str, Any]) -> bool:
    return c.land_parcel.type not in E.STATE_LAND


def _reg_ok_standard(c: M.Case, ctx: dict[str, Any]) -> bool:
    return bool(c.case_ref) and c.fee_paid and not c.direct_uda_enforcement


def _reg_ok_direct(c: M.Case, ctx: dict[str, Any]) -> bool:
    return bool(c.case_ref) and c.fee_paid and c.direct_uda_enforcement


def _halted(c: M.Case, ctx: dict[str, Any]) -> bool:
    return bool(c.halt_reason) and not c.halt_reason.get("resolved")


def _submit_ok(c: M.Case, ctx: dict[str, Any]) -> bool:
    return bool(ctx.get("submit_ok"))


GUARDS: dict[str, Guard] = {
    "state_land": _state_land, "private": _private, "reg_ok_standard": _reg_ok_standard,
    "reg_ok_direct": _reg_ok_direct, "halted": _halted, "submit_ok": _submit_ok,
}

_INFO_FROM = (S.ENTITLEMENT_CHECK, S.REGISTERED, S.UNDER_REVIEW, S.DECISION_PENDING, S.ESCALATED_TO_UDA)
_HALT_FROM = (S.DRAFT, S.REGISTERED, S.UNDER_REVIEW, S.AWAITING_CLEARANCES, S.INSPECTION)

TABLE: list[Transition] = [
    # ---- main flow (plan.md Deliverable 3, rows 2-27) ----
    Transition(S.DRAFT, "HUMAN_SUBMIT", S.SUBMITTED, "HUMAN:APPLICANT", "submit_ok"),
    Transition(S.SUBMITTED, "ROUTE_AFTER_SUBMIT", S.ENTITLEMENT_CHECK, "ORCHESTRATOR->DS", "state_land"),
    Transition(S.SUBMITTED, "ROUTE_AFTER_SUBMIT", S.REGISTERED, "ORCHESTRATOR->LA", "private"),
    Transition(S.ENTITLEMENT_CHECK, "DS_CONFIRM", S.ENTITLEMENT_CONFIRMED, "HUMAN:DS_LAND_OFFICER"),
    Transition(S.ENTITLEMENT_CHECK, "DS_REFUSE", S.REJECTED, "HUMAN:DS_LAND_OFFICER"),
    Transition(S.ENTITLEMENT_CONFIRMED, "ADVANCE_TO_LA", S.REGISTERED, "ORCHESTRATOR->LA"),
    Transition(S.REGISTERED, "REGISTRATION_COMPLETE", S.UNDER_REVIEW, "LA_POOL", "reg_ok_standard"),
    Transition(S.REGISTERED, "DIRECT_UDA_ROUTE", S.ESCALATED_TO_UDA, "ORCHESTRATOR->UDA", "reg_ok_direct"),
    Transition(S.UNDER_REVIEW, "CLEARANCES_REQUIRED", S.AWAITING_CLEARANCES, "LA_POOL"),
    Transition(S.UNDER_REVIEW, "NO_CLEARANCES_NEEDED", S.INSPECTION, "LA_POOL"),
    Transition(S.AWAITING_CLEARANCES, "ALL_CLEARANCES_RESOLVED", S.INSPECTION, "ORCHESTRATOR->LA"),
    Transition(S.AWAITING_CLEARANCES, "CLEARANCE_REJECTED_OR_TIMEOUT", S.DECISION_PENDING, "LA_POOL"),
    Transition(S.INSPECTION, "INSPECTION_RECORDED", S.DECISION_PENDING, "HUMAN:LA_TECHNICAL_OFFICER"),
    Transition(S.DECISION_PENDING, "LA_APPROVE", S.APPROVED, "HUMAN:LA_AUTHORISED_OFFICER"),
    Transition(S.DECISION_PENDING, "LA_REJECT", S.REJECTED, "HUMAN:LA_AUTHORISED_OFFICER"),
    Transition(S.DECISION_PENDING, "LA_ESCALATE", S.ESCALATED_TO_UDA, "HUMAN->UDA"),
    Transition(S.ESCALATED_TO_UDA, "UDA_DECIDE", S.UDA_DECISION, "HUMAN:UDA"),
    Transition(S.UDA_DECISION, "APPLY_UDA_APPROVAL", S.APPROVED, "ORCHESTRATOR->LA"),
    Transition(S.UDA_DECISION, "APPLY_UDA_REJECTION", S.REJECTED, "ORCHESTRATOR->LA"),
    Transition(S.APPROVED, "ISSUE_PERMIT", S.PERMIT_ISSUED, "ORCHESTRATOR"),
    Transition(S.PERMIT_ISSUED, "START_CONSTRUCTION", S.CONSTRUCTION, "APPLICANT"),
    Transition(S.CONSTRUCTION, "REQUEST_COC", S.COC_REQUESTED, "APPLICANT->CONFORMITY"),
    Transition(S.COC_REQUESTED, "AS_BUILT_SCREENED", S.COC_INSPECTION, "CONFORMITY_POOL"),
    Transition(S.COC_INSPECTION, "COC_APPROVE", S.COC_ISSUED, "HUMAN:COC_INSPECTOR"),
    Transition(S.COC_INSPECTION, "COC_DEVIATIONS", S.DEVIATIONS_FOUND, "HUMAN:COC_INSPECTOR"),
    Transition(S.DEVIATIONS_FOUND, "RESUBMIT_COC", S.COC_REQUESTED, "APPLICANT->CONFORMITY"),
    # ---- officer handling of halted (low confidence / mismatch / outside configuration) stages ----
    *[Transition(s, "HALT_REJECT", S.REJECTED, "HUMAN:LA_AUTHORISED_OFFICER", "halted") for s in _HALT_FROM],
    *[Transition(s, "HALT_ESCALATE", S.ESCALATED_TO_UDA, "HUMAN->UDA", "halted")
      for s in _HALT_FROM if s != S.DRAFT],
    # ---- side states ----
    *[Transition(s, "REQUEST_INFO", S.INFO_REQUESTED, "HUMAN") for s in _INFO_FROM],
    Transition(S.INFO_REQUESTED, "INFO_RESPONDED", "@return_state", "APPLICANT"),
    Transition(S.PERMIT_ISSUED, "PERMIT_EXPIRE", S.PERMIT_EXPIRED, "TIMER"),
    Transition(S.CONSTRUCTION, "PERMIT_EXPIRE", S.PERMIT_EXPIRED, "TIMER"),
    Transition(S.PERMIT_ISSUED, "RENEWAL_REQUEST", S.RENEWAL_REQUESTED, "APPLICANT"),
    Transition(S.CONSTRUCTION, "RENEWAL_REQUEST", S.RENEWAL_REQUESTED, "APPLICANT"),
    Transition(S.PERMIT_EXPIRED, "RENEWAL_REQUEST", S.RENEWAL_REQUESTED, "APPLICANT"),
    Transition(S.RENEWAL_REQUESTED, "RENEWAL_APPROVE", "@renewal_target", "HUMAN:LA_AUTHORISED_OFFICER"),
    Transition(S.RENEWAL_REQUESTED, "RENEWAL_REJECT", S.PERMIT_EXPIRED, "HUMAN:LA_AUTHORISED_OFFICER"),
    Transition(S.REJECTED, "APPEAL_FILE", S.APPEAL, "APPLICANT"),
    Transition(S.DEVIATIONS_FOUND, "APPEAL_FILE", S.APPEAL, "APPLICANT"),
    Transition(S.APPEAL, "APPEAL_UPHOLD", "@appeal_uphold", "HUMAN"),
    Transition(S.APPEAL, "APPEAL_DISMISS", "@appeal_origin", "HUMAN"),
]

_INDEX: dict[tuple[S, str], list[Transition]] = {}
for _t in TABLE:
    _INDEX.setdefault((_t.source, _t.event), []).append(_t)


def resolve_target(case: M.Case, target: S | str) -> S:
    if isinstance(target, S):
        return target
    if target == "@return_state":
        if case.return_state is None:
            raise TransitionError("no return_state recorded")
        return case.return_state
    if target == "@renewal_target":
        rs = case.return_state
        return rs if rs in (S.PERMIT_ISSUED, S.CONSTRUCTION) else S.CONSTRUCTION
    if target == "@appeal_uphold":
        return S.COC_INSPECTION if case.appeal_origin_state == S.DEVIATIONS_FOUND else S.UNDER_REVIEW
    if target == "@appeal_origin":
        if case.appeal_origin_state is None:
            raise TransitionError("no appeal origin recorded")
        return case.appeal_origin_state
    raise TransitionError(f"unknown dynamic target {target}")


# states whose entry should remember where to come back to
_REMEMBER = {"REQUEST_INFO": "return_state", "PERMIT_EXPIRE": "return_state", "RENEWAL_REQUEST": "return_state"}


def apply(session: Session, case: M.Case, event: str, *, expected_version: int | None = None,
          ctx: dict[str, Any] | None = None) -> S:
    """Validate and apply a transition atomically. Returns the new state."""
    ctx = ctx or {}
    candidates = _INDEX.get((case.state, event))
    if not candidates:
        raise TransitionError(f"event {event} not allowed from state {case.state.value}")
    if expected_version is not None and expected_version != case.state_version:
        raise ConflictError(f"expected_state_version {expected_version} != {case.state_version}")
    chosen: Transition | None = None
    for t in candidates:
        if t.guard is None or GUARDS[t.guard](case, ctx):
            chosen = t
            break
    if chosen is None:
        raise TransitionError(f"guard failed for {event} from {case.state.value}")
    new_state = resolve_target(case, chosen.target)
    old_state, old_version = case.state, case.state_version
    values: dict[str, Any] = {"state": new_state, "state_version": old_version + 1, "updated_at": clock.now()}
    if event in _REMEMBER:
        values["return_state"] = old_state
    if event == "APPEAL_FILE":
        values["appeal_origin_state"] = old_state
    if event == "INFO_RESPONDED":
        values["return_state"] = None
    session.flush()
    res = session.execute(update(M.Case).where(M.Case.id == case.id, M.Case.state_version == old_version)
                          .values(**values))
    if res.rowcount != 1:  # type: ignore[attr-defined]
        raise ConflictError("concurrent modification of case (optimistic lock)")
    session.refresh(case)
    return new_state


def allowed_events(state: S) -> list[str]:
    return sorted({e for (s, e) in _INDEX if s == state})
