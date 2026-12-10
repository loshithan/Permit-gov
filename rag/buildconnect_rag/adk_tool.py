"""Thin Google ADK-compatible tool boundary; no agent is constructed here."""
from __future__ import annotations

from typing import Any

from .retrieval import retrieve_regulatory_evidence


def retrieve_building_regulations(
    question: str,
    application_context: dict[str, Any] | None = None,
) -> dict[str, object]:
    """Retrieve cited building-regulation passages for an agent question.

    `application_context` may include category, jurisdiction, and authority filters.
    Pass only non-sensitive context; this module does not need applicant identifiers.
    """
    context = application_context or {}
    return retrieve_regulatory_evidence(
        query=question,
        category=context.get("category") if isinstance(context.get("category"), str) else None,
        jurisdiction=context.get("jurisdiction") if isinstance(context.get("jurisdiction"), str) else None,
        authority=context.get("authority") if isinstance(context.get("authority"), str) else None,
    )
