"""Shared ADK pool supervisor runner (FR-003, FR-016).

* Specialists are plain, deterministic functions (tools) so statutory maths stays in code.
* In LLM_MODE=live the supervisor is a real Google ADK LlmAgent hierarchy (Gemini Developer API, no
  Vertex) that invokes the specialist tools; in mock mode the same specialists run directly.
* Guardrails: no agent may emit a human-gated state or claim an approval/signature (Constitution I).
* Pools never touch the database: they receive a scoped slice and return a CallbackEnvelope.
"""
from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from ...config import get_settings
from ...domain import enums as E
from ...domain.ruleset_engine import RuleSetEngine
from ...llm.provider import assert_no_vertex_ai, get_model
from ...workspace.port import WorkspacePort, get_workspace
from .contracts import ActionOut, CallbackEnvelope, Citation, HandoverPackage, JobModel, canonical, sign
from .extractors import Extractor, get_extractor

log = logging.getLogger(__name__)

PROHIBITED_NEXT_STATES = {
    E.CaseState.APPROVED, E.CaseState.REJECTED, E.CaseState.PERMIT_ISSUED, E.CaseState.COC_ISSUED,
    E.CaseState.ENTITLEMENT_CONFIRMED, E.CaseState.UDA_DECISION, E.CaseState.DEVIATIONS_FOUND,
}
_CLAIM = re.compile(r"\b(I|we|this agent)\s+((hereby|will|shall|can)\s+)?(approve|reject|sign|issue)s?\b|"
                    r"\b(permit|certificate)\s+(is|has been)\s+(approved|issued|signed)\b", re.I)


class ProhibitedActionError(RuntimeError):
    """An agent attempted (or claimed) a statutory action reserved for a human officer."""


def scan_for_prohibited(node: Any, path: str = "") -> None:
    if isinstance(node, str):
        if _CLAIM.search(node):
            raise ProhibitedActionError(f"prohibited statutory claim at {path or 'root'}: {node[:80]!r}")
    elif isinstance(node, dict):
        for k, v in node.items():
            if k in {"approved_by", "signed_by", "issued_by"} and v:
                raise ProhibitedActionError(f"agents may not set {k}")
            scan_for_prohibited(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            scan_for_prohibited(v, f"{path}[{i}]")


@dataclass
class SpecialistResult:
    outputs: dict[str, Any]
    confidence: float
    citations: list[Citation] = field(default_factory=list)
    handover_reasons: list[E.HandoverReason] = field(default_factory=list)
    recommendation: str | None = None
    inputs: dict[str, Any] = field(default_factory=dict)


@dataclass
class Specialist:
    name: str
    description: str
    fn: Callable[[PoolContext], SpecialistResult]
    prompt: str = ""


@dataclass
class PoolContext:
    job: JobModel
    engine: RuleSetEngine
    workspace: WorkspacePort
    extractor: Extractor
    prior: dict[str, SpecialistResult] = field(default_factory=dict)

    @property
    def slice(self) -> dict[str, Any]:
        return self.job.scoped_case_slice

    def read(self, drive_file_id: str) -> bytes:
        return self.workspace.get_file(drive_file_id)


def combine_confidence(*scores: float, consistency_penalty: float = 1.0) -> float:
    """Confidence = min(ExtractionConfidence, RuleCoverageScore) x ConsistencyPenalty  (plan Deliverable 2)."""
    return round(max(0.0, min(1.0, min(scores) * consistency_penalty)), 3) if scores else 0.0


class PoolSupervisor:
    pool: E.Pool
    supervisor_name: str
    always_statutory_handover: bool = False
    supervisor_prompt = (
        "You are the {pool} Supervisor Agent in a Sri Lankan building-permit case-management system. "
        "Coordinate your specialist agents using ADK tools, enforce RuleSet v{ruleset_version}, verify every "
        "finding cites a rule_id and document_id, and compute aggregate confidence. You NEVER approve, reject, "
        "sign, or issue any permit or certificate. Always hand over to the designated human gate when "
        "confidence < threshold, documents conflict, rules are missing, or a statutory decision is required.")

    def __init__(self, workspace: WorkspacePort | None = None, extractor: Extractor | None = None):
        s = get_settings()
        self.workspace = workspace or get_workspace()
        self.extractor = extractor or get_extractor(s.llm_mode, s.llm_model)

    # ---- to be provided by each pool ----
    def plan(self, job: JobModel) -> list[Specialist]:
        raise NotImplementedError

    def summarize(self, job: JobModel, ctx: PoolContext) -> tuple[str | None, str, str | None, list[dict[str, Any]],
                                                                   list[dict[str, Any]], str | None]:
        """returns (recommendation, summary, gate_name, evidence, cited_rules, next_suggested_state)"""
        raise NotImplementedError

    # ---- ADK graph (real Google ADK agents) ----
    def build_adk_agent(self, job: JobModel, specialists: list[Specialist], ctx: PoolContext):
        from google.adk.agents import LlmAgent

        assert_no_vertex_ai()
        model = get_model(self.supervisor_name)
        allowed = {f"run_{sp.name}" for sp in specialists}

        def before_tool(tool, args, tool_context):  # noqa: ANN001
            if tool.name not in allowed:
                return {"error": f"tool {tool.name} not permitted for this pool"}
            return None

        def after_model(callback_context, llm_response):  # noqa: ANN001
            text = "".join(getattr(p, "text", "") or "" for p in getattr(getattr(llm_response, "content", None), "parts", []) or [])
            scan_for_prohibited(text, "model_output")
            return None

        subs = []
        for sp in specialists:
            def _tool(_sp: Specialist = sp) -> dict[str, Any]:
                res = _sp.fn(ctx)
                ctx.prior[_sp.name] = res
                return {"agent": _sp.name, "confidence": res.confidence, "outputs": res.outputs}
            _tool.__name__ = f"run_{sp.name}"
            _tool.__doc__ = sp.description
            subs.append(LlmAgent(name=sp.name, model=model, description=sp.description,
                                 instruction=sp.prompt or f"Call run_{sp.name} once and report its result verbatim.",
                                 tools=[_tool], before_tool_callback=before_tool, after_model_callback=after_model))
        return LlmAgent(name=self.supervisor_name, model=model, description=f"{self.pool.value} pool supervisor",
                        instruction=self.supervisor_prompt.format(pool=self.pool.value,
                                                                  ruleset_version=job.ruleset_version),
                        sub_agents=subs, before_tool_callback=before_tool, after_model_callback=after_model)  # type: ignore[arg-type]

    def _run_live(self, agent: Any, specialists: list[Specialist]) -> None:
        import asyncio

        from google.adk.runners import InMemoryRunner
        from google.genai import types

        async def go() -> None:
            runner = InMemoryRunner(agent=agent, app_name=self.supervisor_name)
            sess = await runner.session_service.create_session(app_name=self.supervisor_name, user_id="orchestrator")
            msg = types.Content(role="user", parts=[types.Part(text="Process this job: run every specialist once, in order.")])
            async for _ in runner.run_async(user_id="orchestrator", session_id=sess.id, new_message=msg):
                pass

        asyncio.run(go())

    # ---- main entry ----
    def handle(self, job_dict: dict[str, Any]) -> CallbackEnvelope:
        job = JobModel.model_validate(job_dict)
        if job.target_pool != self.pool:
            raise ValueError(f"job for {job.target_pool} delivered to {self.pool}")
        engine = RuleSetEngine(job.scoped_case_slice.get("ruleset_slice", {}), job.ruleset_version)
        ctx = PoolContext(job, engine, self.workspace, self.extractor)
        specialists = self.plan(job)
        if get_settings().llm_mode == "live":
            try:
                self._run_live(self.build_adk_agent(job, specialists, ctx), specialists)
            except ProhibitedActionError:
                raise
            except Exception as e:  # noqa: BLE001 - provider overload / outage must not strand the case
                # The model only orchestrates: every specialist is deterministic code, so the job still completes.
                log.warning("%s: live supervisor unavailable (%s); running specialists directly",
                            self.supervisor_name, type(e).__name__)
            missing = [sp.name for sp in specialists if sp.name not in ctx.prior]
            for sp in specialists:  # tools the model skipped are executed deterministically
                if sp.name in missing:
                    ctx.prior[sp.name] = sp.fn(ctx)
        else:
            for sp in specialists:
                ctx.prior[sp.name] = sp.fn(ctx)

        actions: list[ActionOut] = []
        reasons: list[E.HandoverReason] = []
        for sp in specialists:
            r = ctx.prior[sp.name]
            thr = engine.confidence_threshold(sp.name)
            if r.confidence < thr and E.HandoverReason.CONFIDENCE_BELOW_THRESHOLD not in r.handover_reasons:
                r.handover_reasons.append(E.HandoverReason.CONFIDENCE_BELOW_THRESHOLD)
            for h in r.handover_reasons:
                if h not in reasons:
                    reasons.append(h)
            actions.append(ActionOut(agent_name=sp.name, model_id=getattr(self.extractor, "model_id", None),
                                     outputs=r.outputs, confidence_score=r.confidence, citations=r.citations,
                                     inputs=r.inputs))
        recommendation, summary, gate, evidence, cited, next_state = self.summarize(job, ctx)
        agg = combine_confidence(*[a.confidence_score for a in actions])
        if self.always_statutory_handover and E.HandoverReason.STATUTORY_DECISION_REQUIRED not in reasons:
            reasons.insert(0, E.HandoverReason.STATUTORY_DECISION_REQUIRED)
        sup_outputs = {"recommendation": recommendation, "summary": summary, "stage": job.scoped_case_slice.get("stage")}
        actions.append(ActionOut(agent_name=self.supervisor_name, outputs=sup_outputs, confidence_score=agg,
                                 citations=[Citation(**c) for c in cited if set(c) <= {"rule_id", "clause", "document_id", "excerpt"}]))
        env = CallbackEnvelope(
            job_id=job.job_id, case_id=job.case_id, pool=self.pool, idempotency_key=job.idempotency_key,
            ruleset_version=job.ruleset_version, handover_required=bool(reasons), handover_reasons=reasons,
            next_suggested_state=next_state or job.scoped_case_slice.get("state", "DRAFT"),
            recommendation=recommendation, aggregate_confidence=agg, agent_actions=actions,
            handover_package=HandoverPackage(summary=summary, evidence=evidence, cited_rules=cited, gate_name=gate),
            stage=job.scoped_case_slice.get("stage"))
        self.guard(env)
        return env

    def guard(self, env: CallbackEnvelope) -> None:
        try:
            if E.CaseState(env.next_suggested_state) in PROHIBITED_NEXT_STATES:
                raise ProhibitedActionError(f"agent suggested human-gated state {env.next_suggested_state}")
        except ValueError:
            pass
        scan_for_prohibited(env.model_dump(mode="json"))


def post_callback(env: CallbackEnvelope, url: str | None = None) -> dict[str, Any]:
    """HMAC-signed callback to the Orchestrator (separate worker processes)."""
    s = get_settings()
    body = canonical(env)
    r = httpx.post((url or s.orchestrator_url) + "/internal/pools/callbacks", content=body,
                   headers={"X-Pool-Signature": sign(body, s.pool_hmac_secret), "Content-Type": "application/json"},
                   timeout=30)
    r.raise_for_status()
    return r.json()


def new_job_id() -> str:
    return str(uuid.uuid4())
