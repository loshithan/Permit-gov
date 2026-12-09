"""T018: orchestrator <-> pool contract tests against specs/001-sl-house-permit-system/contracts/*."""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
import yaml

from src.domain import enums as E
from src.orchestrator import dispatcher, service
from src.orchestrator.app import create_app
from src.pools.common.contracts import canonical
from tests.helpers import CLEAN_METRICS

CONTRACTS = next(p for p in (Path(__file__).resolve().parents[4] / "specs" / "001-sl-house-permit-system" / "contracts",
                             Path(__file__).resolve().parents[3] / "specs" / "001-sl-house-permit-system" / "contracts")
                 if p.exists())
EVENT_SCHEMA = json.loads((CONTRACTS / "inter-pool-events.schema.json").read_text(encoding="utf8"))
OPENAPI = yaml.safe_load((CONTRACTS / "orchestrator-pools.openapi.yaml").read_text(encoding="utf8"))

LA, UDA, INSP = "la.auth@example.lk", "uda.director@example.lk", "coc.inspector@example.lk"
SMALL = {**CLEAN_METRICS, "floor_area_sqm": 100}


def openapi_schema(name: str) -> dict:
    return {"$ref": f"#/components/schemas/{name}", "components": OPENAPI["components"]}


def _strip_nullable(node):
    """OpenAPI 3.0 `nullable` -> JSON Schema type union so jsonschema can validate."""
    if isinstance(node, dict):
        node = {k: _strip_nullable(v) for k, v in node.items()}
        if node.pop("nullable", False) and "type" in node:
            node["type"] = [node["type"], "null"]
    elif isinstance(node, list):
        node = [_strip_nullable(v) for v in node]
    return node


OPENAPI["components"] = _strip_nullable(OPENAPI["components"])
FORMATS = jsonschema.FormatChecker()


@pytest.fixture()
def recorded(env, monkeypatch):
    """Record every PoolJob payload handed to a pool and every callback envelope applied."""
    jobs, envelopes = [], []
    real_handle_supervisor = dispatcher._supervisor

    class Spy:
        def __init__(self, inner):
            self.inner = inner

        def handle(self, payload):
            jobs.append(payload)
            return self.inner.handle(payload)

    monkeypatch.setattr(dispatcher, "_supervisor", lambda pool: Spy(real_handle_supervisor(pool)))
    real_apply = service.apply_callback

    def spy_apply(envelope):
        envelopes.append(envelope)
        return real_apply(envelope)

    monkeypatch.setattr(service, "apply_callback", spy_apply)
    return env, jobs, envelopes


def run_flows(env):
    """LA approval + CoC, State grant, UDA escalation -> exercises every pool and task type."""
    a, cid = env.submitted_case(metrics=SMALL)
    env.to_awaiting_inspection(cid)
    env.inspect(cid)
    env.decide(LA, cid, "APPROVE")
    a.post(f"/cases/{cid}/start-construction", {"idempotency_key": env.key("sc")})
    env.drawing(a, cid, SMALL, kind="AS_BUILT")
    photo = env.upload(a, cid, "AS_BUILT_PHOTO", {"legibility": 0.9})
    assert a.post(f"/cases/{cid}/coc-request", {"as_built_document_ids": [photo], "declaration_signed": True,
                                                "idempotency_key": env.key("coc")}).status_code == 202
    a2, c2 = env.submitted_case(land="State grant")
    env.upload(env.api("ds.officer@example.lk"), c2, "DS_REGISTER_EXTRACT", {"legibility": 0.95, "arrears_amount": 0})
    a3, c3 = env.submitted_case(metrics={**CLEAN_METRICS, "floor_area_sqm": 520})
    env.api(LA).post(f"/cases/{c3}/fee-confirmation")
    return cid, c2, c3


def test_pool_job_payloads_match_queue_contract(recorded):
    env, jobs, _ = recorded
    run_flows(env)
    assert jobs
    validator = jsonschema.Draft202012Validator(EVENT_SCHEMA, format_checker=FORMATS)
    for payload in jobs:
        errors = sorted(validator.iter_errors(payload), key=lambda e: list(e.path))
        assert not errors, f"{payload['task_type']}: {[e.message for e in errors]}"
    schema_tasks = set(EVENT_SCHEMA["properties"]["task_type"]["enum"])
    assert {j["task_type"] for j in jobs} <= schema_tasks
    assert {j["target_pool"] for j in jobs} <= set(EVENT_SCHEMA["properties"]["target_pool"]["enum"])
    assert {j["target_pool"] for j in jobs} >= {"INTAKE", "LA_PERMIT", "DIVISIONAL_SECRETARIAT", "UDA_ESCALATION", "CONFORMITY"}


def test_enums_cover_contract_enums():
    assert {p.value for p in E.POOL_QUEUES} == set(EVENT_SCHEMA["properties"]["target_pool"]["enum"])
    assert {t.value for t in E.TaskType} >= set(EVENT_SCHEMA["properties"]["task_type"]["enum"])
    spec_decisions = set(OPENAPI["components"]["schemas"]["RecordHumanDecisionRequest"]["properties"]["decision"]["enum"])
    assert spec_decisions <= {d.value for d in E.Decision}
    spec_reasons = set(OPENAPI["components"]["schemas"]["PoolCallbackEnvelope"]["properties"]["handover_reasons"]["items"]["enum"])
    assert spec_reasons <= {r.value for r in E.HandoverReason}


def test_callback_envelopes_match_openapi_schema(recorded):
    env, _, envelopes = recorded
    run_flows(env)
    assert envelopes
    validator = jsonschema.Draft202012Validator(openapi_schema("PoolCallbackEnvelope"), format_checker=FORMATS)
    for e in envelopes:
        body = json.loads(canonical(e))
        errors = [f"{list(x.path)}: {x.message}" for x in validator.iter_errors(body)]
        assert not errors, f"{e.pool}: {errors}"
        assert body["agent_actions"] and all(0 <= a["confidence_score"] <= 1 for a in body["agent_actions"])
        assert not {"PERMIT_ISSUED", "COC_ISSUED", "APPROVED", "REJECTED"} & {body["next_suggested_state"]}, "agents never decide"


def test_handover_response_matches_openapi_schema(env):
    a, cid = env.submitted_case(metrics=SMALL)
    env.to_awaiting_inspection(cid)
    env.inspect(cid)
    body = env.api(LA).get(f"/cases/{cid}/handover").json()
    validator = jsonschema.Draft202012Validator(openapi_schema("HumanHandoverPackage"), format_checker=FORMATS)
    errs = [f"{list(x.path)}: {x.message}" for x in validator.iter_errors(body)]
    assert not errs, errs
    r = env.decide(LA, cid, "APPROVE")
    errors = [f"{list(x.path)}: {x.message}" for x in jsonschema.Draft202012Validator(openapi_schema("HumanDecisionResponse")).iter_errors(r)]
    assert not errors, errors


def test_case_creation_matches_contract(env):
    a, cid = env.new_case()
    body = env.api("applicant@example.lk").get(f"/cases/{cid}").json()
    assert body["state"] == "DRAFT" and body["id"] == cid
    created = env.client.post("/api/v1/cases", headers={"Authorization": "Bearer dev:applicant@example.lk"}, json={
        "authority_id": env.ids["LA-PILOT-MC"], "preferred_language": "ta", "applicant": {"full_name": "A B", "nic": "851234567V"},
        "land_parcel": {"type": "private", "deed_or_instrument_no": "D1", "survey_plan_no": "S1", "extent_perches": 8}})
    assert created.status_code == 201
    errors = [f"{list(x.path)}: {x.message}" for x in jsonschema.Draft202012Validator(openapi_schema("CaseSummary")).iter_errors(created.json())]
    assert not errors, errors


def test_every_contract_path_is_implemented(env):
    import re
    served = create_app().openapi()["paths"]

    def norm(path: str) -> str:
        path = path[len("/api/v1"):] if path.startswith("/api/v1") else path
        return re.sub(r"\{[^}]+\}", "{}", path)

    implemented = {(norm(p), m.lower()) for p, ops in served.items() for m in ops}
    for path, ops in OPENAPI["paths"].items():
        for method in ops:
            assert (norm(path), method.lower()) in implemented, f"{method.upper()} {path} not implemented"


def test_contract_version_is_exposed():
    from src.pools.common.contracts import CONTRACT_VERSION
    assert CONTRACT_VERSION
