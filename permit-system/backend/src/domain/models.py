"""SQLAlchemy ORM models for the canonical entities (see specs/001-.../data-model.md)."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from .. import clock
from . import enums as E
from .types import JSONType, UTCDateTime


def _enum(py: type, length: int = 40) -> Enum:
    return Enum(py, native_enum=False, length=length, validate_strings=True,
                values_callable=lambda x: [m.value for m in x])


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class Base(DeclarativeBase):
    pass


class Authority(Base):
    __tablename__ = "authorities"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name_en: Mapped[str] = mapped_column(Text)
    name_si: Mapped[str] = mapped_column(Text, default="")
    name_ta: Mapped[str] = mapped_column(Text, default="")
    institution_type: Mapped[E.InstitutionType] = mapped_column(_enum(E.InstitutionType))
    drive_root_folder_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Local Authorities point at the UDA office that receives their escalations.
    uda_authority_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("authorities.id"), nullable=True)


class OfficerAccount(Base):
    __tablename__ = "officer_accounts"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    full_name: Mapped[str] = mapped_column(Text)
    role: Mapped[E.Role] = mapped_column(_enum(E.Role))
    authority_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("authorities.id"), nullable=True)
    google_subject: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class RuleSet(Base):
    __tablename__ = "rulesets"
    __table_args__ = (UniqueConstraint("authority_id", "version"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    authority_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("authorities.id"))
    version: Mapped[str] = mapped_column(String(32))
    status: Mapped[E.RuleSetStatus] = mapped_column(_enum(E.RuleSetStatus), default=E.RuleSetStatus.DRAFT)
    effective_from: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    source_sheet_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSONType)
    published_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("officer_accounts.id"), nullable=True)
    checksum_sha256: Mapped[str] = mapped_column(String(64))


class Applicant(Base):
    __tablename__ = "applicants"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    user_subject: Mapped[str] = mapped_column(String(255), unique=True)
    full_name: Mapped[str] = mapped_column(Text)
    nic_or_passport_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    nic_masked: Mapped[str | None] = mapped_column(String(16), nullable=True)
    nic_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    email: Mapped[str] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text, nullable=True)  # stored encrypted
    preferred_language: Mapped[E.Lang] = mapped_column(_enum(E.Lang, 4), default=E.Lang.EN)
    retention_purge_after: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    anonymized_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class LandParcel(Base):
    __tablename__ = "land_parcels"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    authority_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("authorities.id"))
    ds_authority_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("authorities.id"), nullable=True)
    type: Mapped[E.LandType] = mapped_column(_enum(E.LandType))
    deed_or_instrument_no: Mapped[str] = mapped_column(Text)
    survey_plan_no: Mapped[str] = mapped_column(Text)
    lot_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    extent_perches: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    assessment_no: Mapped[str | None] = mapped_column(Text, nullable=True)
    ward_or_zone: Mapped[str | None] = mapped_column(Text, nullable=True)
    geo_coordinates: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)


class Case(Base):
    __tablename__ = "cases"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    case_ref: Mapped[str | None] = mapped_column(String(40), unique=True, nullable=True)
    authority_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("authorities.id"))
    ruleset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("rulesets.id"), nullable=True)
    applicant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applicants.id"))
    land_parcel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("land_parcels.id"))
    state: Mapped[E.CaseState] = mapped_column(_enum(E.CaseState), default=E.CaseState.DRAFT)
    return_state: Mapped[E.CaseState | None] = mapped_column(_enum(E.CaseState), nullable=True)
    current_pool: Mapped[E.Pool] = mapped_column(_enum(E.Pool), default=E.Pool.INTAKE)
    direct_uda_enforcement: Mapped[bool] = mapped_column(Boolean, default=False)
    processing_fee_lkr: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    fee_paid: Mapped[bool] = mapped_column(Boolean, default=False)
    sla_due_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    drive_folder_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    state_version: Mapped[int] = mapped_column(Integer, default=1)
    # Orchestrator-owned working data (never written by pools directly).
    halt_reason: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    pending_handover: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    registration_done: Mapped[bool] = mapped_column(Boolean, default=False)
    entered_ds: Mapped[bool] = mapped_column(Boolean, default=False)
    escalated_to_uda: Mapped[bool] = mapped_column(Boolean, default=False)
    uda_conditions: Mapped[list[Any] | None] = mapped_column(JSONType, nullable=True)
    info_request_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    appeal_origin_state: Mapped[E.CaseState | None] = mapped_column(_enum(E.CaseState), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=clock.now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=clock.now, onupdate=clock.now)

    applicant: Mapped[Applicant] = relationship()
    land_parcel: Mapped[LandParcel] = relationship()
    authority: Mapped[Authority] = relationship()
    ruleset: Mapped[RuleSet | None] = relationship()


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    doc_type: Mapped[E.DocType] = mapped_column(_enum(E.DocType))
    filename: Mapped[str | None] = mapped_column(Text, nullable=True)
    drive_file_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    docs_doc_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    mime_type: Mapped[str] = mapped_column(String(128), default="application/octet-stream")
    sha256: Mapped[str] = mapped_column(String(64))
    visibility_scope: Mapped[E.Visibility] = mapped_column(
        _enum(E.Visibility), default=E.Visibility.APPLICANT_AND_ALL_ASSIGNED)
    verification_status: Mapped[E.Verification] = mapped_column(_enum(E.Verification), default=E.Verification.PENDING)
    extracted_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    uploaded_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=clock.now)


class Drawing(Base):
    __tablename__ = "drawings"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    drawing_kind: Mapped[E.DrawingKind] = mapped_column(_enum(E.DrawingKind))
    version_no: Mapped[int] = mapped_column(Integer, default=1)
    drive_file_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    architect_reg_no: Mapped[str | None] = mapped_column(Text, nullable=True)
    architect_signed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    engineer_reg_no: Mapped[str | None] = mapped_column(Text, nullable=True)
    engineer_signed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    declared_metrics: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    agent_extracted_metrics: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    precheck_findings: Mapped[list[Any] | None] = mapped_column(JSONType, nullable=True)


class Clearance(Base):
    __tablename__ = "clearances"
    __table_args__ = (UniqueConstraint("case_id", "agency_code", "trigger_rule_id"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    agency_code: Mapped[str] = mapped_column(String(32))
    agency_email: Mapped[str | None] = mapped_column(Text, nullable=True)
    trigger_rule_id: Mapped[str] = mapped_column(Text)
    channel: Mapped[E.ClearanceChannel] = mapped_column(_enum(E.ClearanceChannel))
    status: Mapped[E.ClearanceStatus] = mapped_column(_enum(E.ClearanceStatus), default=E.ClearanceStatus.REQUESTED)
    chase_count: Mapped[int] = mapped_column(Integer, default=0)
    last_chased_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    response_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id"), nullable=True)
    conditions_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    portal_token: Mapped[str] = mapped_column(String(64), unique=True, default=lambda: uuid.uuid4().hex)
    sla_breached: Mapped[bool] = mapped_column(Boolean, default=False)


class Inspection(Base):
    __tablename__ = "inspections"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    inspection_type: Mapped[E.InspectionType] = mapped_column(_enum(E.InspectionType))
    officer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("officer_accounts.id"), nullable=True)
    calendar_event_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    scheduled_start: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    scheduled_end: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    checklist_template: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    officer_findings: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    outcome: Mapped[E.InspectionOutcome] = mapped_column(_enum(E.InspectionOutcome), default=E.InspectionOutcome.SCHEDULED)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class AgentAction(Base):
    """Immutable, append-only (DB trigger blocks UPDATE/DELETE)."""

    __tablename__ = "agent_actions"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(160), unique=True)
    pool: Mapped[E.Pool] = mapped_column(_enum(E.Pool))
    agent_name: Mapped[str] = mapped_column(String(64))
    agent_version: Mapped[str] = mapped_column(String(32), default="1.0.0")
    model_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ruleset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("rulesets.id"), nullable=True)
    ruleset_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    inputs_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    outputs_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    citations: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    confidence_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    handover_triggered: Mapped[bool] = mapped_column(Boolean, default=False)
    handover_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=clock.now)


class HumanDecision(Base):
    """Immutable, append-only. CHECK enforces a >=10 char rationale when departing from the agent."""

    __tablename__ = "human_decisions"
    __table_args__ = (
        CheckConstraint(
            "(NOT departed_from_recommendation) OR (rationale IS NOT NULL AND length(trim(rationale)) >= 10)",
            name="ck_departure_requires_rationale"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(160), unique=True)
    gate_name: Mapped[E.Gate] = mapped_column(_enum(E.Gate))
    officer_id: Mapped[str] = mapped_column(String(64))
    officer_name_snapshot: Mapped[str] = mapped_column(Text)
    officer_role_snapshot: Mapped[str] = mapped_column(Text)
    referenced_agent_action_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_actions.id"), nullable=True)
    agent_recommendation: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision: Mapped[E.Decision] = mapped_column(_enum(E.Decision))
    departed_from_recommendation: Mapped[bool] = mapped_column(Boolean, default=False)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    cited_rules: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    conditions: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    signature_attestation: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    state_before: Mapped[str | None] = mapped_column(String(40), nullable=True)
    state_after: Mapped[str | None] = mapped_column(String(40), nullable=True)
    response_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=clock.now)


class Permit(Base):
    __tablename__ = "permits"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), unique=True)
    permit_no: Mapped[str] = mapped_column(String(48), unique=True)
    issued_by_decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("human_decisions.id"))
    conditions: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    issued_at: Mapped[datetime] = mapped_column(UTCDateTime, default=clock.now)
    valid_until: Mapped[datetime] = mapped_column(UTCDateTime)
    extension_months_used: Mapped[int] = mapped_column(Integer, default=0)
    work_started_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[E.PermitStatus] = mapped_column(_enum(E.PermitStatus), default=E.PermitStatus.ACTIVE)
    signed_pdf_drive_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    pdf_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reminders_sent: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    renewal_request: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)


class Certificate(Base):
    __tablename__ = "certificates"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), unique=True)
    coc_no: Mapped[str | None] = mapped_column(String(48), unique=True, nullable=True)
    inspection_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("inspections.id"), nullable=True)
    issued_by_decision_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("human_decisions.id"), nullable=True)
    status: Mapped[E.CertStatus] = mapped_column(_enum(E.CertStatus), default=E.CertStatus.DRAFT)
    deviations: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    draft_doc_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    issued_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    signed_pdf_drive_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    pdf_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    recipient_type: Mapped[str] = mapped_column(String(32))
    recipient_address: Mapped[str] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(String(16), default="GMAIL")
    language: Mapped[E.Lang] = mapped_column(_enum(E.Lang, 4))
    template_key: Mapped[str] = mapped_column(String(64))
    subject: Mapped[str] = mapped_column(Text)
    body_rendered: Mapped[str] = mapped_column(Text)
    status: Mapped[E.NotifStatus] = mapped_column(_enum(E.NotifStatus), default=E.NotifStatus.QUEUED)
    gmail_message_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(160), unique=True)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=clock.now)


class PoolJob(Base):
    """Transactional outbox + queue record."""

    __tablename__ = "pool_jobs"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    target_pool: Mapped[E.Pool] = mapped_column(_enum(E.Pool))
    task_type: Mapped[E.TaskType] = mapped_column(_enum(E.TaskType))
    idempotency_key: Mapped[str] = mapped_column(String(160), unique=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONType)
    status: Mapped[E.JobStatus] = mapped_column(_enum(E.JobStatus), default=E.JobStatus.PENDING)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=clock.now)


class SecurityEvent(Base):
    """Audit log for blocked cross-institution access attempts (SC-006)."""

    __tablename__ = "security_events"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    actor: Mapped[str] = mapped_column(Text)
    role: Mapped[str | None] = mapped_column(String(40), nullable=True)
    authority_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    action: Mapped[str] = mapped_column(Text)
    case_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=clock.now)


class CaseRefSequence(Base):
    __tablename__ = "case_ref_sequences"
    authority_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("authorities.id"), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_value: Mapped[int] = mapped_column(Integer, default=0)


class IdempotencyRecord(Base):
    """Replay protection for human-initiated API calls (FR-012)."""

    __tablename__ = "idempotency_records"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    scope: Mapped[str] = mapped_column(String(80))
    response_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=clock.now)
