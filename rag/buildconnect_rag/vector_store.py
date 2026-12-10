"""Persistent ChromaDB storage for clause-aware regulatory chunks."""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import chromadb

from .embeddings import EmbeddingProvider
from .schemas import Category, Chunk, Status

_BATCH_SIZE = 64


def _embedding_text(chunk: Chunk) -> str:
    context = [chunk.document_title, chunk.section_title or "", chunk.text]
    return "\n".join(part for part in context if part)


def _metadata(chunk: Chunk, category: str) -> dict[str, str | int | bool]:
    return {
        "chunk_id": chunk.chunk_id,
        "document_id": chunk.document_id,
        "document_title": chunk.document_title,
        "authority": chunk.authority,
        "jurisdiction": chunk.jurisdiction,
        "category": category,
        "categories": ",".join(item.value for item in chunk.categories),
        "section_number": chunk.section_number or "",
        "section_title": chunk.section_title or "",
        "page_number": chunk.page_number,
        "page_end": chunk.page_end,
        "effective_date": chunk.effective_date.isoformat() if chunk.effective_date else "",
        "version": chunk.version,
        "source_url": chunk.source_url,
        "verification_status": chunk.verification_status.value,
        "needs_review": chunk.needs_review,
    }


class ChromaVectorStore:
    def __init__(self, collection: Any):
        self._collection = collection

    @classmethod
    def persistent(cls, path: str | Path, collection_name: str = "buildconnect_regulations") -> ChromaVectorStore:
        db_path = Path(path)
        db_path.mkdir(parents=True, exist_ok=True)
        client = chromadb.PersistentClient(path=str(db_path))
        collection = client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        return cls(collection)

    def count(self) -> int:
        """Number of indexed entries (0 means nothing has been ingested yet)."""
        return int(self._collection.count())

    def upsert_chunks(self, chunks: Iterable[Chunk], embedder: EmbeddingProvider) -> int:
        records: list[tuple[str, Chunk, str]] = []
        for chunk in chunks:
            categories = [category.value for category in chunk.categories] or [""]
            for category in dict.fromkeys(categories):
                records.append((f"{chunk.chunk_id}::{category or 'uncategorized'}", chunk, category))

        for offset in range(0, len(records), _BATCH_SIZE):
            batch = records[offset:offset + _BATCH_SIZE]
            vectors = embedder.embed([_embedding_text(chunk) for _, chunk, _ in batch])
            if len(vectors) != len(batch):
                raise ValueError("embedding provider returned a different vector count than requested")
            self._collection.upsert(
                ids=[record_id for record_id, _, _ in batch],
                documents=[chunk.text for _, chunk, _ in batch],
                embeddings=vectors,
                metadatas=[_metadata(chunk, category) for _, chunk, category in batch],
            )
        return len(records)

    def query(
        self,
        vector: list[float],
        top_k: int,
        category: Category | str | None = None,
        jurisdiction: str | None = None,
        authority: str | None = None,
    ) -> dict[str, Any]:
        conditions: list[dict[str, object]] = [
            {"verification_status": {"$ne": Status.SUPERSEDED.value}},
        ]
        if category is not None:
            value = category.value if isinstance(category, Category) else category
            conditions.append({"category": value})
        if jurisdiction is not None:
            conditions.append({"jurisdiction": jurisdiction})
        if authority is not None:
            conditions.append({"authority": authority})
        where: dict[str, object] = conditions[0] if len(conditions) == 1 else {"$and": conditions}
        return self._collection.query(
            query_embeddings=[vector],
            n_results=top_k,
            where=where,
            include=["documents", "metadatas", "distances"],
        )
