"""Client port for the independent regulatory RAG service (rag/buildconnect_rag).

Pools never import the RAG package: they call its HTTP boundary when ``REGULATION_RAG_URL`` is set.
Only the question text and a category are sent - never applicant identifiers or document content.
Retrieved passages are supporting evidence for the officer; a similarity score is not legal applicability.
"""
from __future__ import annotations

from typing import Any, Protocol

import httpx

from ...config import get_settings


class RegulationRetriever(Protocol):
    def retrieve(self, query: str, category: str | None = None, jurisdiction: str | None = None,
                 authority: str | None = None, top_k: int = 3) -> dict[str, Any] | None:
        """Return the RAG RetrievalResponse dict, ``None`` when not configured, or ``{"error": ...}`` on failure."""


class NullRetriever:
    def retrieve(self, query: str, category: str | None = None, jurisdiction: str | None = None,
                 authority: str | None = None, top_k: int = 3) -> dict[str, Any] | None:
        return None


class HttpRetriever:
    def __init__(self, base_url: str, timeout: float = 15.0):
        self.base_url, self.timeout = base_url.rstrip("/"), timeout

    def retrieve(self, query: str, category: str | None = None, jurisdiction: str | None = None,
                 authority: str | None = None, top_k: int = 3) -> dict[str, Any] | None:
        body = {k: v for k, v in {"query": query, "category": category, "jurisdiction": jurisdiction,
                                  "authority": authority, "top_k": top_k}.items() if v is not None}
        try:
            r = httpx.post(f"{self.base_url}/retrieve", json=body, timeout=self.timeout)
            r.raise_for_status()
            data = r.json()
            return data if isinstance(data, dict) else {"error": "unexpected response"}
        except Exception as e:  # noqa: BLE001 - regulation evidence is supporting only; never fail the job
            return {"error": type(e).__name__}


_override: RegulationRetriever | None = None


def set_regulation_retriever(r: RegulationRetriever | None) -> None:
    """Test / wiring hook."""
    global _override
    _override = r


def get_regulation_retriever() -> RegulationRetriever:
    if _override is not None:
        return _override
    url = get_settings().regulation_rag_url
    return HttpRetriever(url) if url else NullRetriever()
