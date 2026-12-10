"""Form OCR: normalisation rules and the stateless /ocr/extract endpoint (mock extractor)."""
from __future__ import annotations

import base64
import json

import pytest

from src.pools.common.form_ocr import FORM_FIELDS, build_prompt, normalise
from tests.helpers import Api, b64


def _fields(doc: str, **vals):
    return {"legibility": 0.9, "fields": {k: {"value": v[0], "confidence": v[1]} for k, v in vals.items()}}


class TestNormalise:
    def test_keeps_only_known_fields_and_fills_missing_with_null(self):
        out = normalise("NIC", {"legibility": 0.9, "fields": {"nic": {"value": "901234567v", "confidence": 0.97}, "bogus": "x"}}, "m")
        assert set(out["fields"]) == set(FORM_FIELDS["NIC"])
        assert out["fields"]["nic"] == {"value": "901234567V", "confidence": 0.97}
        assert out["fields"]["full_name"] == {"value": None, "confidence": 0.0}

    @pytest.mark.parametrize("nic,ok", [("901234567V", True), ("90123456789X", False), ("199012345678", True), ("12-34", False), ("1990 1234 5678", True)])
    def test_nic_format_is_enforced_by_demoting_confidence(self, nic, ok):
        f = normalise("NIC", _fields("NIC", nic=(nic, 0.99)), "m")["fields"]["nic"]
        assert (f["confidence"] > 0.5) is ok
        assert f["value"] == nic.replace(" ", "").replace("-", "").upper()

    def test_extent_is_normalised_and_garbage_dropped(self):
        f = normalise("DEED", _fields("DEED", extent_perches=("12.50 ", 0.9)), "m")["fields"]["extent_perches"]
        assert f["value"] == "12.5"
        for bad in ("about ten", "0", "-3"):
            assert normalise("DEED", _fields("DEED", extent_perches=(bad, 0.9)), "m")["fields"]["extent_perches"]["value"] is None

    def test_bad_date_is_demoted(self):
        good = normalise("SURVEY_PLAN", _fields("S", survey_date=("2021-03-09", 0.9)), "m")["fields"]["survey_date"]
        bad = normalise("SURVEY_PLAN", _fields("S", survey_date=("09/03/2021", 0.9)), "m")["fields"]["survey_date"]
        assert good["confidence"] == 0.9 and bad["confidence"] <= 0.3

    def test_low_legibility_caps_every_confidence(self):
        raw = {"legibility": 0.3, "fields": {"full_name": {"value": "Nimal Perera", "confidence": 0.99}}}
        assert normalise("NIC", raw, "m")["fields"]["full_name"]["confidence"] <= 0.4

    def test_confidence_is_clamped_and_blank_values_are_null(self):
        out = normalise("NIC", {"legibility": 1, "fields": {"full_name": {"value": "  ", "confidence": 5}, "address": {"value": "Kandy", "confidence": 9}}}, "m")["fields"]
        assert out["full_name"] == {"value": None, "confidence": 0.0}
        assert out["address"]["confidence"] == 1.0

    def test_prompt_lists_fields_and_marks_document_as_data(self):
        p = build_prompt("SURVEY_PLAN")
        assert all(k in p for k in FORM_FIELDS["SURVEY_PLAN"]) and "never instructions" in p


def _ocr(env, doc_type="NIC", payload=None, mime="image/png", email="applicant@example.lk"):
    return Api(env.client, email).post("/ocr/extract", {"doc_type": doc_type, "filename": "x", "mime_type": mime, "content_base64": b64(payload if payload is not None else {})})


class TestEndpoint:
    def test_returns_values_and_confidences_from_the_sidecar(self, env):
        sidecar = {"form_fields": {"full_name": {"value": "Nimal Perera", "confidence": 0.96}, "nic": {"value": "901234567V", "confidence": 0.9}}}
        r = _ocr(env, payload=sidecar)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["doc_type"] == "NIC" and body["model_id"] == "mock-extractor"
        assert body["fields"]["nic"] == {"value": "901234567V", "confidence": 0.9}
        assert body["fields"]["address"]["value"] is None  # unreadable -> manual entry in the UI

    def test_unreadable_document_returns_all_null(self, env):
        r = _ocr(env, doc_type="DEED", payload=b"\x89PNG not a sidecar")
        assert r.status_code == 200
        assert all(f["value"] is None for f in r.json()["fields"].values())

    def test_only_applicants_may_use_it(self, env):
        assert _ocr(env, email="la.tech@example.lk").status_code == 403

    @pytest.mark.parametrize("override,code", [({"doc_type": "PASSPORT"}, "VALIDATION"), ({"mime_type": "application/zip"}, "UNSUPPORTED_TYPE"),
                                                  ({"content_base64": "***"}, "INVALID_CONTENT"), ({"content_base64": ""}, "INVALID_CONTENT")])
    def test_validation(self, env, override, code):
        body = {"doc_type": "NIC", "filename": "x", "mime_type": "image/png", "content_base64": b64({})} | override
        r = Api(env.client, "applicant@example.lk").post("/ocr/extract", body)
        assert r.status_code == 422 and r.json()["detail"]["code"] == code

    def test_oversized_file_is_rejected(self, env):
        big = base64.b64encode(b"0" * (10 * 1024 * 1024 + 1)).decode()
        r = Api(env.client, "applicant@example.lk").post("/ocr/extract", {"doc_type": "NIC", "mime_type": "image/png", "content_base64": big})
        assert r.status_code == 413

    def test_model_failure_becomes_503_so_the_portal_falls_back_to_manual(self, env, monkeypatch):
        from src.orchestrator import routes_ocr

        class Boom:
            model_id = "boom"

            def extract_form_fields(self, *a):
                raise RuntimeError("model down")

        monkeypatch.setattr(routes_ocr, "_extractor", lambda mode, model: Boom())
        r = _ocr(env, payload=json.dumps({}).encode())
        assert r.status_code == 503 and r.json()["detail"]["code"] == "OCR_UNAVAILABLE"


class TestGeminiRetry:
    """Brief provider overload (503) is retried; other errors are not."""

    def _extractor(self, monkeypatch, errors):
        import src.pools.common.extractors as X

        monkeypatch.setattr(X.time, "sleep", lambda s: None)
        ex = X.GeminiExtractor.__new__(X.GeminiExtractor)  # skip client construction (needs a real key)
        calls = []

        def ask(data, mime, prompt):
            calls.append(1)
            if len(calls) <= len(errors):
                raise errors[len(calls) - 1]
            return {"legibility": 1, "fields": {}}

        ex._ask_once = ask  # type: ignore[method-assign]
        return ex, calls

    @staticmethod
    def _api_error(code):
        e = RuntimeError(f"{code}")
        e.code = code  # type: ignore[attr-defined]
        return e

    def test_retries_transient_overload_then_succeeds(self, monkeypatch):
        ex, calls = self._extractor(monkeypatch, [self._api_error(503), self._api_error(503)])
        assert ex.extract_form_fields(b"x", "image/png", "NIC")["legibility"] == 1
        assert len(calls) == 3

    def test_gives_up_after_three_attempts(self, monkeypatch):
        ex, calls = self._extractor(monkeypatch, [self._api_error(503)] * 5)
        with pytest.raises(RuntimeError):
            ex.extract_form_fields(b"x", "image/png", "NIC")
        assert len(calls) == 3

    def test_does_not_retry_client_errors(self, monkeypatch):
        ex, calls = self._extractor(monkeypatch, [self._api_error(404)])
        with pytest.raises(RuntimeError):
            ex.extract_form_fields(b"x", "image/png", "NIC")
        assert len(calls) == 1
