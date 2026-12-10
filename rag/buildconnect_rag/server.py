"""Minimal HTTP boundary so other services can query the module without importing it.

Standard library only (no web framework dependency):

    python -m buildconnect_rag.server            # listens on 0.0.0.0:8090

    GET  /health    -> {"status": "ok", "indexed_chunks": <int>}
    POST /retrieve  {"query": str, "category"?: str, "jurisdiction"?: str, "authority"?: str, "top_k"?: int}
                    -> RetrievalResponse JSON (passages, source_documents, insufficient_evidence)

An empty index answers immediately with ``insufficient_evidence: true`` and never calls the embedding
provider. Callers must send only non-sensitive context: no applicant identifiers are needed here.
"""
from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .schemas import Category
from .vector_store import ChromaVectorStore

MAX_BODY_BYTES = 64 * 1024
MAX_TOP_K = 10


class RetrievalService:
    """Lazy wiring of store + embedder; injectable for tests."""

    def __init__(self, store: ChromaVectorStore | None = None, retriever: Any | None = None):
        self._store = store
        self._retriever = retriever

    @property
    def store(self) -> ChromaVectorStore:
        if self._store is None:
            path = Path(os.getenv("BUILDCONNECT_RAG_DB_PATH", ".buildconnect-rag/chroma"))
            self._store = ChromaVectorStore.persistent(
                path, os.getenv("BUILDCONNECT_RAG_COLLECTION", "buildconnect_regulations"))
        return self._store

    def indexed_chunks(self) -> int:
        return self.store.count()

    def retrieve(self, body: dict[str, Any]) -> dict[str, Any]:
        query = body.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string")
        category = body.get("category")
        if category is not None:
            category = Category(category)  # ValueError on unknown category
        top_k = body.get("top_k", 3)
        if not isinstance(top_k, int) or isinstance(top_k, bool) or not 1 <= top_k <= MAX_TOP_K:
            raise ValueError(f"top_k must be an integer between 1 and {MAX_TOP_K}")
        filters = {k: body[k] for k in ("jurisdiction", "authority") if isinstance(body.get(k), str) and body[k]}
        if self.indexed_chunks() == 0:
            return {"query": query, "passages": [], "source_documents": [], "insufficient_evidence": True}
        if self._retriever is None:
            from .embeddings import GeminiEmbedder
            from .retrieval import RegulatoryRetriever

            self._retriever = RegulatoryRetriever(self.store, GeminiEmbedder())
        response = self._retriever.retrieve_regulatory_evidence(
            query, category, filters.get("jurisdiction"), filters.get("authority"), top_k)
        return response.model_dump(mode="json")


def make_handler(service: RetrievalService) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            if self.path != "/health":
                return self._send(404, {"error": "not found"})
            try:
                self._send(200, {"status": "ok", "indexed_chunks": service.indexed_chunks()})
            except Exception as e:  # noqa: BLE001
                self._send(503, {"status": "unavailable", "error": type(e).__name__})

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/retrieve":
                return self._send(404, {"error": "not found"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return self._send(400, {"error": "invalid Content-Length"})
            if length <= 0 or length > MAX_BODY_BYTES:
                return self._send(413 if length > MAX_BODY_BYTES else 400, {"error": "body required, max 64 KiB"})
            try:
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("body must be a JSON object")
                payload = service.retrieve(body)
            except (ValueError, json.JSONDecodeError) as e:
                return self._send(422, {"error": str(e)})
            except Exception as e:  # noqa: BLE001 - embedding/provider failure
                return self._send(503, {"error": f"retrieval unavailable: {type(e).__name__}"})
            self._send(200, payload)

        def log_message(self, fmt: str, *args: Any) -> None:  # queries are not logged
            return

    return Handler


def main() -> None:
    host = os.getenv("BUILDCONNECT_RAG_HOST", "0.0.0.0")
    port = int(os.getenv("BUILDCONNECT_RAG_PORT", "8090"))
    server = ThreadingHTTPServer((host, port), make_handler(RetrievalService()))
    print(f"buildconnect-rag listening on {host}:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
