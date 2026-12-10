"""Document / drawing extraction used by pool specialists.

MockExtractor (LLM_MODE=mock): deterministic, reads an optional JSON sidecar embedded in the file
bytes - this lets tests simulate blurry scans, tampering, mismatched identities, deviating as-built.
GeminiExtractor (LLM_MODE=live): Gemini Developer API via google-genai (never Vertex AI), JSON output.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Protocol

from ...llm.provider import assert_no_vertex_ai
from .form_ocr import build_prompt

FORM_OCR_ATTEMPTS = 3
_RETRYABLE = {429, 500, 502, 503, 504}


class Extractor(Protocol):
    model_id: str

    def inspect_document(self, data: bytes, mime: str, doc_type: str) -> dict[str, Any]: ...
    def extract_drawing_metrics(self, data: bytes, mime: str) -> dict[str, Any]: ...
    def extract_form_fields(self, data: bytes, mime: str, doc_type: str) -> dict[str, Any]: ...


def _sidecar(data: bytes) -> dict[str, Any] | None:
    try:
        obj = json.loads(data.decode("utf-8"))
        return obj if isinstance(obj, dict) else None
    except (UnicodeDecodeError, ValueError):
        return None


class MockExtractor:
    model_id = "mock-extractor"

    def inspect_document(self, data: bytes, mime: str, doc_type: str) -> dict[str, Any]:
        sc = _sidecar(data) or {}
        return {"legibility": float(sc.get("legibility", 0.95)), "fields": sc.get("fields", {}),
                "tamper": bool(sc.get("tamper", False)), "handwritten": bool(sc.get("handwritten", False)),
                "conditions": sc.get("conditions", []), "arrears_amount": sc.get("arrears_amount"),
                "agency_status": sc.get("agency_status"), "agency_conditions": sc.get("agency_conditions")}

    def extract_drawing_metrics(self, data: bytes, mime: str) -> dict[str, Any]:
        sc = _sidecar(data) or {}
        return {"metrics": sc.get("extracted_metrics"), "resolution_ok": bool(sc.get("resolution_ok", True)),
                "scale_bar": bool(sc.get("scale_bar", True))}

    def extract_form_fields(self, data: bytes, mime: str, doc_type: str) -> dict[str, Any]:
        sc = _sidecar(data) or {}
        return {"legibility": float(sc.get("legibility", 0.95)), "fields": sc.get("form_fields", {})}


class GeminiExtractor:
    """Live extraction. PII is not echoed into prompts beyond what the document itself contains."""

    def __init__(self, model: str = "gemini-3.5-flash-lite"):
        assert_no_vertex_ai()
        from google import genai

        key = os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise RuntimeError("GOOGLE_API_KEY required for live extraction")
        self._client = genai.Client(api_key=key, vertexai=False)
        self.model_id = model

    def _ask(self, data: bytes, mime: str, prompt: str) -> dict[str, Any]:
        from google.genai import types

        resp = self._client.models.generate_content(
            model=self.model_id,
            contents=[types.Part.from_bytes(data=data, mime_type=mime), prompt],  # type: ignore[arg-type]
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
        return json.loads(resp.text or "{}")

    def inspect_document(self, data: bytes, mime: str, doc_type: str) -> dict[str, Any]:
        out = self._ask(data, mime, (
            f"Inspect this {doc_type} document. Do not guess unreadable text. Return JSON: "
            '{"legibility": 0..1, "fields": {"owner_name":..,"nic":..,"survey_plan_no":..,"lot_no":..,'
            '"deed_no":..}, "tamper": bool, "handwritten": bool, "conditions": [{"id":..,"kind":..,"value":..}],'
            ' "arrears_amount": number|null, "agency_status": "APPROVED|CONDITIONAL|REJECTED"|null,'
            ' "agency_conditions": string|null}. Use null for fields you cannot read.'))
        out.setdefault("legibility", 0.0)
        return out

    def extract_drawing_metrics(self, data: bytes, mime: str) -> dict[str, Any]:
        out = self._ask(data, mime, (
            "Extract building metrics from this drawing. Return JSON: {\"metrics\": {\"floor_area_sqm\":..,"
            "\"storeys\":..,\"height_m\":..,\"plot_coverage_pct\":..,\"setbacks_m\":{\"front\":..,\"rear\":..,"
            "\"left\":..,\"right\":..}}, \"resolution_ok\": bool, \"scale_bar\": bool}. Null when unreadable."))
        return out

    def extract_form_fields(self, data: bytes, mime: str, doc_type: str) -> dict[str, Any]:
        # Interactive call: ride out brief provider overload (429 / 5xx) with a short backoff.
        prompt = build_prompt(doc_type)
        for attempt in range(1, FORM_OCR_ATTEMPTS + 1):
            try:
                return self._ask(data, mime, prompt)
            except Exception as e:  # noqa: BLE001
                if attempt == FORM_OCR_ATTEMPTS or getattr(e, "code", None) not in _RETRYABLE:
                    raise
                time.sleep(1.5 * attempt)
        raise AssertionError("unreachable")


def get_extractor(mode: str, model: str) -> Extractor:
    return GeminiExtractor(model) if mode == "live" else MockExtractor()  # type: ignore[return-value]
