"""Index a JSONL chunk file into the configured persistent Chroma collection."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from .embeddings import EmbeddingProvider, GeminiEmbedder
from .schemas import Chunk
from .vector_store import ChromaVectorStore


def index_chunks_file(
    input_path: str | Path,
    database_path: str | Path = ".buildconnect-rag/chroma",
    collection_name: str = "buildconnect_regulations",
    embedder: EmbeddingProvider | None = None,
) -> int:
    source = Path(input_path)
    chunks = [
        Chunk.model_validate_json(line)
        for line in source.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    store = ChromaVectorStore.persistent(database_path, collection_name)
    return store.upsert_chunks(chunks, embedder or GeminiEmbedder())


if __name__ == "__main__":
    input_file = sys.argv[1]
    db_path = os.getenv("BUILDCONNECT_RAG_DB_PATH", ".buildconnect-rag/chroma")
    collection = os.getenv("BUILDCONNECT_RAG_COLLECTION", "buildconnect_regulations")
    print(index_chunks_file(input_file, db_path, collection), "category-indexed chunks stored")
