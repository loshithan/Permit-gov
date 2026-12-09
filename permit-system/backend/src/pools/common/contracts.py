"""Typed, versioned Orchestrator<->Pool contracts (inter-pool-events.schema.json / PoolCallbackEnvelope)."""
from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ...domain.enums import HandoverReason, Pool, TaskType

CONTRACT_VERSION = "1.0.0"


class JobModel(BaseModel):
    model_config = ConfigDict(extra="allow")
    job_id: str
    idempotency_key: str = Field(min_length=8)
    case_id: str
    authority_id: str
    ruleset_version: str
    target_pool: Pool
    task_type: TaskType
    scoped_case_slice: dict[str, Any]
    dispatched_at: str


class Citation(BaseModel):
    rule_id: str | None = None
    clause: str | None = None
    document_id: str | None = None
    excerpt: str | None = None


class ActionOut(BaseModel):
    agent_name: str
    agent_version: str = "1.0.0"
    model_id: str | None = None
    outputs: dict[str, Any]
    confidence_score: float = Field(ge=0, le=1)
    citations: list[Citation] = []
    inputs: dict[str, Any] = {}


class HandoverPackage(BaseModel):
    summary: str = ""
    evidence: list[dict[str, Any]] = []
    cited_rules: list[dict[str, Any]] = []
    gate_name: str | None = None


class CallbackEnvelope(BaseModel):
    model_config = ConfigDict(extra="allow")
    job_id: str
    case_id: str
    pool: Pool
    idempotency_key: str
    ruleset_version: str
    handover_required: bool
    handover_reasons: list[HandoverReason] = []
    next_suggested_state: str
    recommendation: str | None = None
    aggregate_confidence: float = Field(ge=0, le=1)
    agent_actions: list[ActionOut]
    handover_package: HandoverPackage = HandoverPackage()
    stage: str | None = None
    contract_version: str = CONTRACT_VERSION


def sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify(body: bytes, signature: str, secret: str) -> bool:
    return hmac.compare_digest(sign(body, secret), signature or "")


def canonical(envelope: CallbackEnvelope) -> bytes:
    return json.dumps(envelope.model_dump(mode="json", exclude_none=True), sort_keys=True, separators=(",", ":")).encode()
