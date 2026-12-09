"""Pool 4 - UDA Escalation: triage, interpretation, committee paper."""
from __future__ import annotations

from ...domain import enums as E
from ..common.base_supervisor import (
    PoolContext,
    PoolSupervisor,
    Specialist,
    SpecialistResult,
    combine_confidence,
)
from ..common.contracts import Citation, JobModel

H = E.HandoverReason


def _metrics(ctx: PoolContext) -> dict:
    ds = [d for d in ctx.slice.get("drawings", []) if d["kind"] != "AS_BUILT"]
    return ds[-1]["declared_metrics"] if ds else {}


def triage_agent(ctx: PoolContext) -> SpecialistResult:
    reasons = ctx.slice.get("escalation_reasons", [])
    direct, clause = ctx.engine.uda_direct(_metrics(ctx))
    tier = ctx.engine.uda_tier(_metrics(ctx), reasons)
    classification = "LARGE_DEVELOPMENT_DIRECT" if (direct or ctx.slice.get("direct_uda_enforcement")) else \
        ("REGULATORY_VARIANCE" if any("FAIL" in r or "regulation" in r.lower() for r in reasons) else "POLICY_OR_OTHER")
    conf = 0.55 if tier["ambiguous"] else 1.0
    return SpecialistResult(
        outputs={"classification": classification, "target_tier": tier["tier"], "ambiguous_tier": tier["ambiguous"],
                 "delegation_clause": tier["clause"] or clause},
        confidence=conf, handover_reasons=[H.RULE_CONFLICT_OR_MISSING] if tier["ambiguous"] else [],
        citations=[Citation(rule_id="uda_escalation_thresholds", clause=tier["clause"] or clause or "")])


def interpretation_agent(ctx: PoolContext) -> SpecialistResult:
    kb = ctx.engine.c.get("uda_knowledge_base", {})
    pf = ctx.slice.get("prior_findings", {})
    clauses = [{"rule_id": f["rule_id"], "clause": f["clause"]} for f in pf.get("regulation", {}).get("table", [])]
    precedents = kb.get("precedents", [])
    circulars = kb.get("circulars", [])
    missing = not kb  # never fabricate legal citations
    return SpecialistResult(
        outputs={"applicable_clauses": clauses, "precedent_cases": precedents, "circulars": circulars,
                 "knowledge_base_configured": not missing,
                 "risk_notes": ["UDA knowledge base not configured - no precedents or circulars cited"] if missing else []},
        confidence=0.6 if missing else 0.9,
        handover_reasons=[H.RULE_CONFLICT_OR_MISSING] if missing else [],
        citations=[Citation(rule_id=c["rule_id"], clause=c["clause"]) for c in clauses])


def committee_paper_agent(ctx: PoolContext) -> SpecialistResult:
    tri, interp = ctx.prior["triage_agent"], ctx.prior["interpretation_agent"]
    pf = ctx.slice.get("prior_findings", {})
    reg = pf.get("regulation", {})
    adverse = reg.get("fail_count", 0)
    rec = "REJECT" if adverse else "APPROVE"
    body = (f"DRAFT COMMITTEE PAPER - NOT A DECISION\nCase {ctx.slice.get('case_ref')}\nTier: {tri.outputs['target_tier']}\n"
            f"Classification: {tri.outputs['classification']}\nEscalation reasons: {ctx.slice.get('escalation_reasons')}\n"
            f"LA recommendation: {pf.get('la_recommendation')}\nClauses: {interp.outputs['applicable_clauses']}\n"
            "Options: Approve with conditions | Approve with variance | Reject | Return to LA for info")
    doc_id = ctx.workspace.create_doc_draft(f"UDA paper {ctx.slice.get('case_ref')}", body, "uda_committee_paper")
    conf = combine_confidence(tri.confidence, interp.confidence)
    return SpecialistResult(
        outputs={"draft_doc_id": doc_id, "options": ["APPROVE", "REJECT", "REQUEST_INFO"], "recommendation": rec},
        confidence=conf, handover_reasons=[H.STATUTORY_DECISION_REQUIRED], recommendation=rec)


class UdaSupervisor(PoolSupervisor):
    pool = E.Pool.UDA_ESCALATION
    supervisor_name = "uda_supervisor"
    always_statutory_handover = True

    def plan(self, job: JobModel) -> list[Specialist]:
        return [Specialist("triage_agent", "Classify escalation and route to UDA tier", triage_agent),
                Specialist("interpretation_agent", "Retrieve verified UDA regulations / precedents", interpretation_agent),
                Specialist("committee_paper_agent", "Draft committee paper (Google Docs DRAFT)", committee_paper_agent)]

    def summarize(self, job, ctx):  # noqa: ANN001, ANN201
        tri, cp = ctx.prior["triage_agent"], ctx.prior["committee_paper_agent"]
        reg = job.scoped_case_slice.get("prior_findings", {}).get("regulation", {})
        cited = [{"rule_id": f["rule_id"], "clause": f["clause"], "status": f["status"]} for f in reg.get("table", [])]
        evidence = [{"document_id": None, "doc_type": "COMMITTEE_PAPER_DRAFT", "excerpt_or_finding": cp.outputs["draft_doc_id"]}]
        return cp.recommendation, (f"UDA triage: {tri.outputs['classification']} -> {tri.outputs['target_tier']}. "
                                   f"Committee paper drafted."), E.Gate.UDA_COMMITTEE_DECISION.value, evidence, cited, "ESCALATED_TO_UDA"
