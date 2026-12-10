"""Evidence retrieval with document provenance and verification-aware results."""
from __future__ import annotations

import os
from collections.abc import Callable
from datetime import date
from pathlib import Path

from pydantic import BaseModel

from .embeddings import EmbeddingProvider, GeminiEmbedder
from .schemas import Category, Status
from .vector_store import ChromaVectorStore


class RetrievedPassage(BaseModel):
    chunk_id: str
    text: str
    relevance_score: float
    document_id: str
    document_title: str
    authority: str
    jurisdiction: str
    category: str | None
    categories: list[str]
    section_number: str | None
    section_title: str | None
    page_number: int
    page_end: int
    effective_date: date | None
    version: str
    source_url: str
    verification_status: Status
    needs_review: bool


class SourceDocument(BaseModel):
    document_id: str
    document_title: str
    authority: str
    jurisdiction: str
    version: str
    source_url: str
    verification_status: Status


class RetrievalResponse(BaseModel):
    query: str
    passages: list[RetrievedPassage]
    source_documents: list[SourceDocument]
    insufficient_evidence: bool


Reranker = Callable[[str, list[RetrievedPassage]], list[RetrievedPassage]]


def _optional_date(value: object) -> date | None:
    return date.fromisoformat(value) if isinstance(value, str) and value else None


class RegulatoryRetriever:
    def __init__(
        self,
        store: ChromaVectorStore,
        embedder: EmbeddingProvider,
        reranker: Reranker | None = None,
    ):
        self.store = store
        self.embedder = embedder
        self.reranker = reranker

    def retrieve_regulatory_evidence(
        self,
        query: str,
        category: Category | str | None = None,
        jurisdiction: str | None = None,
        authority: str | None = None,
        top_k: int = 5,
    ) -> RetrievalResponse:
        if not query.strip():
            raise ValueError("query must not be empty")
        if top_k < 1:
            raise ValueError("top_k must be positive")
        query_vectors = self.embedder.embed([query])
        if len(query_vectors) != 1:
            raise ValueError("embedding provider must return exactly one query vector")
        candidate_count = top_k if category is not None else top_k * len(Category)
        raw = self.store.query(query_vectors[0], candidate_count, category, jurisdiction, authority)
        passages: list[RetrievedPassage] = []
        seen_chunks: set[str] = set()
        documents = raw.get("documents") or [[]]
        metadatas = raw.get("metadatas") or [[]]
        distances = raw.get("distances") or [[]]
        ids = raw.get("ids") or [[]]
        for text, metadata, distance, result_id in zip(
            documents[0], metadatas[0], distances[0], ids[0], strict=False
        ):
            if not isinstance(metadata, dict) or text is None:
                continue
            chunk_id = str(metadata.get("chunk_id") or result_id)
            if chunk_id in seen_chunks:
                continue
            seen_chunks.add(chunk_id)
            categories = [item for item in str(metadata.get("categories", "")).split(",") if item]
            passage_category = str(metadata.get("category") or "") or None
            if passage_category and passage_category not in categories:
                categories.append(passage_category)
            passages.append(
                RetrievedPassage(
                    chunk_id=chunk_id,
                    text=str(text),
                    relevance_score=1.0 - float(distance),
                    document_id=str(metadata["document_id"]),
                    document_title=str(metadata["document_title"]),
                    authority=str(metadata["authority"]),
                    jurisdiction=str(metadata["jurisdiction"]),
                    category=passage_category,
                    categories=categories,
                    section_number=str(metadata.get("section_number") or "") or None,
                    section_title=str(metadata.get("section_title") or "") or None,
                    page_number=int(metadata["page_number"]),
                    page_end=int(metadata["page_end"]),
                    effective_date=_optional_date(metadata.get("effective_date")),
                    version=str(metadata["version"]),
                    source_url=str(metadata["source_url"]),
                    verification_status=Status(str(metadata["verification_status"])),
                    needs_review=bool(metadata.get("needs_review", False)),
                )
            )
            if len(passages) >= top_k:
                break
        if self.reranker is not None:
            passages = self.reranker(query, passages)[:top_k]
        unique_sources: dict[str, SourceDocument] = {}
        for passage in passages:
            unique_sources.setdefault(
                passage.document_id,
                SourceDocument(
                    document_id=passage.document_id,
                    document_title=passage.document_title,
                    authority=passage.authority,
                    jurisdiction=passage.jurisdiction,
                    version=passage.version,
                    source_url=passage.source_url,
                    verification_status=passage.verification_status,
                ),
            )
        return RetrievalResponse(
            query=query,
            passages=passages,
            source_documents=list(unique_sources.values()),
            insufficient_evidence=not any(
                passage.verification_status == Status.VERIFIED and not passage.needs_review
                for passage in passages
            ),
        )


_default_retriever: RegulatoryRetriever | None = None


def configure_default_retriever(retriever: RegulatoryRetriever) -> None:
    """Set the process-level retriever used by the simple ADK-compatible function."""
    global _default_retriever
    _default_retriever = retriever


def _get_default_retriever() -> RegulatoryRetriever:
    global _default_retriever
    if _default_retriever is None:
        path = Path(os.getenv("BUILDCONNECT_RAG_DB_PATH", ".buildconnect-rag/chroma"))
        store = ChromaVectorStore.persistent(
            path,
            os.getenv("BUILDCONNECT_RAG_COLLECTION", "buildconnect_regulations"),
        )
        _default_retriever = RegulatoryRetriever(store, GeminiEmbedder())
    return _default_retriever


def retrieve_regulatory_evidence(
    query: str,
    category: str | None = None,
    jurisdiction: str | None = None,
    authority: str | None = None,
    top_k: int = 5,
) -> dict[str, object]:
    """Retrieve cited regulatory evidence; unverified passages are never confirmed law."""
    category_filter = Category(category) if category is not None else None
    response = _get_default_retriever().retrieve_regulatory_evidence(
        query, category_filter, jurisdiction, authority, top_k
    )
    return response.model_dump(mode="json")
