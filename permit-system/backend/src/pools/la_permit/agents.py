"""Pool 3 - Local Authority Permit: registration, regulation, clearance, inspection, decision-draft."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from ... import clock
from ...domain import enums as E
from ..common.base_supervisor import (
    PoolContext,
    PoolSupervisor,
    Specialist,
    SpecialistResult,
    combine_confidence,
)
from ..common.contracts import Citation, JobModel
from .review import document_review_agent

H = E.HandoverReason
T = E.TaskType


def _latest_metrics(ctx: PoolContext) -> dict[str, Any]:
    drawings = [d for d in ctx.slice.get("drawings", []) if d["kind"] != "AS_BUILT"]
    return drawings[-1]["declared_metrics"] if drawings else {}


def registration_agent(ctx: PoolContext) -> SpecialistResult:
    sl = ctx.slice
    metrics = _latest_metrics(ctx)
    fee = ctx.engine.fee(metrics)
    direct, clause = ctx.engine.uda_direct(metrics)
    case_ref = sl.get("case_ref")
    root = ctx.workspace.ensure_folder(f"{sl.get('authority_code')}/{case_ref}")
    for sub in ("intake", "drawings", "clearances", "permits", "coc"):
        ctx.workspace.ensure_folder(f"{sl.get('authority_code')}/{case_ref}/{sub}")
    if not fee.ok:
        return SpecialistResult(
            outputs={"case_ref": case_ref, "drive_folder_id": root, "fee": None, "direct_uda_enforcement": direct,
                     "note": "fee outside configured categories - officer determination required"},
            confidence=0.0, handover_reasons=[H.OUTSIDE_CONFIGURATION],
            citations=[Citation(rule_id="fee_formula", clause="OUTSIDE_CONFIGURATION")])
    return SpecialistResult(
        outputs={"case_ref": case_ref, "drive_folder_id": root, "fee_lkr": str(fee.amount),
                 "fee_breakdown": fee.breakdown, "fee_clause": fee.clause, "direct_uda_enforcement": direct,
                 "uda_clause": clause, "currency": fee.breakdown.get("currency", "LKR")},
        confidence=1.0, citations=[Citation(rule_id="fee_formula", clause=fee.clause or "")],
        inputs={"floor_area_sqm": metrics.get("floor_area_sqm")})


def regulation_agent(ctx: PoolContext) -> SpecialistResult:
    sl = ctx.slice
    metrics = _latest_metrics(ctx)
    findings = ctx.engine.check_regulations(sl.get("zone"), metrics)
    direct, uda_clause = ctx.engine.uda_direct(metrics)
    reasons = [H.RULE_CONFLICT_OR_MISSING] if any(f.status in {"MISSING", "CONFLICT"} for f in findings) else []
    survey_ok = any(d["doc_type"] == "SURVEY_PLAN" for d in sl["document_refs"])
    conf = 1.0 if survey_ok else 0.5
    if reasons:
        conf = min(conf, 0.4)
    return SpecialistResult(
        outputs={"table": [f.as_dict() for f in findings], "uda_escalation_recommended": direct,
                 "uda_reason": uda_clause, "fail_count": sum(f.status == "FAIL" for f in findings)},
        confidence=conf, handover_reasons=reasons,
        citations=[Citation(rule_id=f.rule_id, clause=f.clause) for f in findings if f.status != "PASS"],
        inputs={"zone": sl.get("zone")})


def clearance_agent(ctx: PoolContext) -> SpecialistResult:
    sl = ctx.slice
    stage = sl.get("stage")
    if stage == "CHASE":
        now = clock.now()
        max_chase = ctx.engine.sla("max_chase_count", 3)
        interval = timedelta(days=ctx.engine.sla("clearance_chase_interval", 0))
        chase: list[Any] = []
        breach: list[Any] = []
        reasons: list[Any] = []
        legs: list[Any] = []
        for c in sl.get("clearances", []):
            last = datetime.fromisoformat(c["last_chased_at"]) if c.get("last_chased_at") else None
            overdue = c.get("due_at") and datetime.fromisoformat(c["due_at"]) < now
            spaced = last is None or now - last >= interval
            if c["status"] in {"REQUESTED", "CHASED"} and overdue and spaced:
                (breach if c["chase_count"] >= max_chase else chase).append(c["clearance_id"])
            if c.get("response_document_id") and c["status"] in {"REQUESTED", "CHASED"}:
                raw = ctx.read(c["response_drive_file_id"])
                ex = ctx.extractor.inspect_document(raw, "application/pdf", "CLEARANCE_RESPONSE")
                legs.append(float(ex.get("legibility", 0)))
        if breach:
            reasons.append(H.OUTSIDE_CONFIGURATION)
        return SpecialistResult({"chase": chase, "sla_breached": breach}, combine_confidence(*legs) if legs else 1.0,
                                handover_reasons=reasons)
    required = ctx.engine.required_clearances(sl.get("parcel", {}), _latest_metrics(ctx))
    return SpecialistResult(
        outputs={"clearance_requests": required, "readiness": "NONE_REQUIRED" if not required else "AWAITING"},
        confidence=1.0, citations=[Citation(rule_id=r["trigger_rule_id"], clause=r["agency_code"]) for r in required])


def inspection_agent(ctx: PoolContext) -> SpecialistResult:
    prior = ctx.slice.get("prior_findings", {})
    table = prior.get("regulation", {}).get("table", [])
    items = [{"item": "Boundary pegs / lot match survey plan", "kind": "STANDARD"},
             {"item": "Street line & access", "kind": "STANDARD"},
             {"item": "Neighbouring structures / drainage / slope", "kind": "STANDARD"}]
    items += [{"item": f"Verify on site: {f['rule_id']} (required {f['required_value']}, proposed {f['proposed_value']})",
               "kind": "FLAGGED", "rule_id": f["rule_id"]} for f in table if f["status"] != "PASS"]
    items += [{"item": f"Confirm clearance condition ({c['agency_code']}): {c['conditions_text']}", "kind": "CLEARANCE"}
              for c in ctx.slice.get("clearances", []) if c.get("conditions_text")]
    slots = ctx.workspace.find_slots(ctx.slice.get("technical_officer_email", "tech@example.invalid"), clock.now(), 3)
    sketch_ok = any(d["doc_type"] == "LOCATION_SKETCH" for d in ctx.slice["document_refs"])
    return SpecialistResult(
        outputs={"checklist": items, "proposed_slots": [{"start": s.start.isoformat(), "end": s.end.isoformat()} for s in slots]},
        confidence=1.0 if sketch_ok and slots else 0.5, handover_reasons=[H.SITE_INSPECTION_REQUIRED])


def decision_draft_agent(ctx: PoolContext) -> SpecialistResult:
    pf = ctx.slice.get("prior_findings", {})
    reg = pf.get("regulation", {})
    clearances = ctx.slice.get("clearances", [])
    insp = pf.get("inspection") or {}
    adverse: list[str] = []
    if reg.get("fail_count"):
        adverse.append(f"{reg['fail_count']} regulation rule(s) FAIL")
    if any(c["status"] == "REJECTED" for c in clearances):
        adverse.append("clearance rejected by agency")
    if any(c["status"] in {"REQUESTED", "CHASED"} and c.get("sla_breached") for c in clearances):
        adverse.append("clearance SLA breached")
    if insp.get("outcome") == "ISSUES_FOUND":
        adverse.append("site inspection reported issues")
    if reg.get("uda_escalation_recommended"):
        rec, why = "ESCALATE", "configured UDA delegation threshold reached"
    elif adverse:
        rec, why = "REJECT", "; ".join(adverse)
    else:
        rec, why = "APPROVE", "all configured checks passed"
    conf = combine_confidence(*[pf.get("min_confidence", 1.0)], consistency_penalty=0.9 if any(c["status"] == "CONDITIONAL" for c in clearances) else 1.0)
    conditions = [c["conditions_text"] for c in clearances if c.get("conditions_text")]
    body = (f"DRAFT - NOT APPROVED OR SIGNED\nCase {ctx.slice.get('case_ref')}\nRecommendation: {rec} ({why})\n"
            f"Conditions: {conditions}\nRuleSet {ctx.job.ruleset_version}")
    doc_id = ctx.workspace.create_doc_draft(f"Decision draft {ctx.slice.get('case_ref')}", body, "la_decision_letter")
    return SpecialistResult(
        outputs={"recommendation": rec, "reason": why, "adverse_findings": adverse, "conditions": conditions,
                 "draft_doc_id": doc_id, "adverse_count": len(adverse)},
        confidence=conf, handover_reasons=[H.STATUTORY_DECISION_REQUIRED], recommendation=rec,
        citations=[Citation(rule_id=r["rule_id"], clause=r["clause"]) for r in reg.get("table", []) if r["status"] != "PASS"])


class LaPermitSupervisor(PoolSupervisor):
    pool = E.Pool.LA_PERMIT
    supervisor_name = "la_permit_supervisor"

    def plan(self, job: JobModel) -> list[Specialist]:
        stage = job.scoped_case_slice.get("stage")
        reg = Specialist("registration_agent", "Case registration, fee from RuleSet, Drive folder", registration_agent)
        rgl = Specialist("regulation_agent", "Deterministic regulation compliance evaluation", regulation_agent)
        clr = Specialist("clearance_agent", "Determine / chase external clearances", clearance_agent)
        ins = Specialist("inspection_agent", "Prepare site inspection checklist & propose slots", inspection_agent)
        dec = Specialist("decision_draft_agent", "Assemble recommendation dossier & draft letter", decision_draft_agent)
        if job.task_type == T.REGISTER_AND_EVALUATE_PERMIT:
            return [reg] if stage == "REGISTER" else [rgl, clr]
        if job.task_type == T.CHASE_CLEARANCES:
            return [clr]
        if job.task_type == T.PREPARE_INSPECTION:
            rev = Specialist("document_review_agent", "Answer the officer's document & regulation review questions with evidence",
                             document_review_agent)
            return [ins, rev]
        if job.task_type == T.DRAFT_LA_DECISION:
            return [dec]
        raise ValueError(f"unsupported task {job.task_type}")

    def summarize(self, job, ctx):  # noqa: ANN001, ANN201
        t, p = job.task_type, ctx.prior
        if t == T.REGISTER_AND_EVALUATE_PERMIT and "registration_agent" in p:
            o = p["registration_agent"].outputs
            return None, f"Registered {o['case_ref']}; fee {o.get('fee_lkr', 'pending officer determination')}.", None, [], \
                [{"rule_id": "fee_formula", "clause": o.get("fee_clause") or "OUTSIDE_CONFIGURATION", "status": "INFO"}], "REGISTERED"
        if t == T.REGISTER_AND_EVALUATE_PERMIT:
            r, c = p["regulation_agent"].outputs, p["clearance_agent"].outputs
            cited = [{"rule_id": f["rule_id"], "clause": f["clause"], "status": f["status"]} for f in r["table"]]
            return None, (f"Regulation check: {r['fail_count']} FAIL; UDA threshold {'reached' if r['uda_escalation_recommended'] else 'not reached'}; "
                          f"{len(c['clearance_requests'])} clearance(s) required."), None, [], cited, "UNDER_REVIEW"
        if t == T.CHASE_CLEARANCES:
            o = p["clearance_agent"].outputs
            return None, f"Chase {len(o['chase'])}, SLA breach {len(o['sla_breached'])}.", None, [], [], "AWAITING_CLEARANCES"
        if t == T.PREPARE_INSPECTION:
            return None, "Inspection checklist prepared; awaiting Technical Officer site visit.", E.Gate.LA_SITE_INSPECTION.value, [], [], "INSPECTION"
        d = p["decision_draft_agent"]
        reg = job.scoped_case_slice.get("prior_findings", {}).get("regulation", {})
        cited = [{"rule_id": f["rule_id"], "clause": f["clause"], "status": f["status"]} for f in reg.get("table", [])]
        evidence = [{"document_id": None, "doc_type": "DRAFT_DOC", "excerpt_or_finding": d.outputs["draft_doc_id"]}]
        return d.recommendation, f"Recommendation {d.recommendation}: {d.outputs['reason']}.", E.Gate.LA_AUTHORISED_DECISION.value, evidence, cited, "DECISION_PENDING"
