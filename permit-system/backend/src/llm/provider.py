"""Non-Vertex model provider factory (Constitution: no Vertex AI at the current phase).

- Gemini Developer API via google-genai with GOOGLE_API_KEY and GOOGLE_GENAI_USE_VERTEXAI=FALSE
- or an ADK LiteLlm wrapper for any other non-Vertex provider (LLM_PROVIDER=litellm)
"""
from __future__ import annotations

import os
import sys
from typing import Any

from ..config import get_settings


class VertexAIForbiddenError(RuntimeError):
    pass


_FALSEY = {"", "0", "false", "no", "off"}


def assert_no_vertex_ai() -> None:
    """Startup assertion: refuse to boot if Vertex AI is enabled or its SDK is loaded."""
    flag = os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "FALSE").strip().lower()
    if flag not in _FALSEY:
        raise VertexAIForbiddenError(
            f"GOOGLE_GENAI_USE_VERTEXAI={flag!r}: Vertex AI is forbidden at this phase (Constitution).")
    loaded = [m for m in sys.modules if m == "vertexai" or m.startswith("vertexai.")]
    if loaded:
        raise VertexAIForbiddenError(f"Vertex AI SDK imported: {loaded[0]}")
    if os.environ.get("GOOGLE_CLOUD_PROJECT") and os.environ.get("GOOGLE_GENAI_USE_VERTEXAI") is None:
        os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "FALSE"  # never let implicit Vertex selection happen
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "FALSE"


def get_model(role: str = "default") -> Any:
    """Return an ADK-compatible model reference for a pool agent."""
    assert_no_vertex_ai()
    s = get_settings()
    if s.llm_provider == "litellm":
        from google.adk.models.lite_llm import LiteLlm

        return LiteLlm(model=os.environ.get("LITELLM_MODEL", s.llm_model))
    if s.llm_mode == "live" and not os.environ.get("GOOGLE_API_KEY"):
        raise RuntimeError("GOOGLE_API_KEY (Gemini Developer API / AI Studio key) is required for LLM_MODE=live")
    return s.llm_model  # ADK resolves a plain model string through google-genai (Developer API)
