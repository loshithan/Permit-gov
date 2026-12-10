"""Embedding providers used by ingestion and query-time retrieval."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol

from google import genai


class EmbeddingProvider(Protocol):
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one vector for each input text, preserving input order."""


class GeminiEmbedder:
    """Google Gemini Developer API embedding client."""

    def __init__(self, model: str = "gemini-embedding-001", client: Any | None = None):
        if client is None:
            client = genai.Client(vertexai=False)
        self._client = client
        self.model = model

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        response = self._client.models.embed_content(model=self.model, contents=list(texts))
        embeddings = getattr(response, "embeddings", None)
        if embeddings is None or len(embeddings) != len(texts):
            raise RuntimeError("Gemini returned an unexpected number of embeddings")
        vectors = [getattr(item, "values", None) for item in embeddings]
        result: list[list[float]] = []
        for vector in vectors:
            if vector is None or not vector:
                raise RuntimeError("Gemini returned an empty embedding")
            result.append([float(value) for value in vector])
        return result
