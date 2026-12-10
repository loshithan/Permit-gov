"""Pool 2 - Divisional Secretariat (State permit / State grant land only)."""
from __future__ import annotations

import re
from statistics import mean
from typing import Any

from ...domain import enums as E
from ..common.base_supervisor import PoolContext, PoolSupervisor, Specialist, SpecialistResult
from ..common.contracts import Citation, JobModel

H = E.HandoverReason


def _norm(v: Any) -> str:
    return re.sub(r"\W+", "", str(v or "")).upper()


def _ldo_docs(ctx: PoolContext) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for d in ctx.slice["document_refs"]:
        raw = ctx.read(d["drive_file_id"])
        ex = ctx.extractor.inspect_document(raw, d.get("mime_type", "application/pdf"), d["doc_type"])
        out.setdefault(d["doc_type"], []).append({**d, "ex": ex})
    return out


def entitlement_agent(ctx: PoolContext) -> SpecialistResult:
    ident, parcel = ctx.slice.get("identity", {}), ctx.slice.get("parcel", {})
    docs = _ldo_docs(ctx)
    instruments = docs.get("LDO_PERMIT", []) + docs.get("LDO_GRANT", [])
    cites: list[Citation] = []
    issues: list[str] = []
    legs: list[float] = []
    status = "ENTITLED"
    if not instruments:
        return SpecialistResult({"status": "UNVERIFIED", "issues": ["no LDO permit/grant supplied"]}, 0.3,
                                handover_reasons=[H.OUTSIDE_CONFIGURATION])
    for d in instruments:
        f, leg = d["ex"].get("fields", {}) or {}, float(d["ex"].get("legibility", 0))
        legs.append(leg)
        if d["ex"].get("tamper"):
            status = "TAMPER_SUSPECTED"
            issues.append("alteration signals on instrument")
        if f.get("nic") and ident.get("nic") and _norm(f["nic"]) != _norm(ident["nic"]):
            status = "IDENTITY_MISMATCH" if status == "ENTITLED" else status
            issues.append("holder NIC differs from applicant NIC")
        if f.get("survey_plan_no") and _norm(f["survey_plan_no"]) != _norm(parcel.get("survey_plan_no")):
            status = "IDENTITY_MISMATCH" if status == "ENTITLED" else status
            issues.append("survey plan reference mismatch")
        cites.append(Citation(document_id=d["document_id"], excerpt="LDO instrument checked"))
    # DS ledger: registered extract (manual fallback supported - no API required)
    ledger = [x for x in docs.get("DS_REGISTER_EXTRACT", [])]
    arrears = None
    if ledger:
        arrears = ledger[0]["ex"].get("arrears_amount")
        legs.append(float(ledger[0]["ex"].get("legibility", 0)))
        cites.append(Citation(document_id=ledger[0]["document_id"], excerpt="DS register extract"))
    else:
        issues.append("no DS register extract: arrears unverified (upload extract or query ledger)")
    if arrears and arrears > 0 and status == "ENTITLED":
        status = "ARREARS_DUE"
        issues.append(f"outstanding arrears {arrears}")
    if status == "ENTITLED" and not ledger:
        status = "UNVERIFIED"
    reasons = [H.STATUTORY_DECISION_REQUIRED]
    if status in {"TAMPER_SUSPECTED", "IDENTITY_MISMATCH"}:
        reasons.append(H.SUSPECTED_TAMPERING_OR_IDENTITY_MISMATCH)
    return SpecialistResult(
        outputs={"status": status, "arrears_amount": arrears, "issues": issues},
        confidence=round(mean(legs), 3) if legs else 0.3, handover_reasons=reasons, citations=cites,
        recommendation={"ENTITLED": "CONFIRM_ENTITLEMENT", "UNVERIFIED": "REQUEST_INFO"}.get(status, "REFUSE_ENTITLEMENT"))


def conditions_agent(ctx: PoolContext) -> SpecialistResult:
    docs = _ldo_docs(ctx)
    instruments = docs.get("LDO_PERMIT", []) + docs.get("LDO_GRANT", [])
    drawings = ctx.slice.get("drawings", [])
    proposed_use = next((d["declared_metrics"].get("use") for d in drawings if d.get("declared_metrics", {}).get("use")), None)
    rules = {r["id"]: r for r in ctx.engine.c.get("ldo_condition_rules", [])}
    matrix, legs, cites = [], [], []
    reasons: list[E.HandoverReason] = []
    for d in instruments:
        legs.append(float(d["ex"].get("legibility", 0)))
        if d["ex"].get("handwritten"):
            legs.append(0.5)
            matrix.append({"condition_id": "handwritten-endorsement", "status": "REQUIRES_DS_INTERPRETATION",
                           "document_id": d["document_id"]})
        for cond in d["ex"].get("conditions", []):
            status = "COMPLIANT"
            if cond.get("kind") == "use" and proposed_use and _norm(cond.get("value")) != _norm(proposed_use):
                status = "CONFLICT"
                reasons.append(H.RULE_CONFLICT_OR_MISSING)
            elif cond.get("kind") not in {r.get("kind") for r in rules.values()} and cond.get("kind") != "use":
                status = "REQUIRES_DS_INTERPRETATION"
            matrix.append({"condition_id": cond.get("id"), "kind": cond.get("kind"), "clause_value": cond.get("value"),
                           "proposed": proposed_use, "status": status, "document_id": d["document_id"]})
            cites.append(Citation(rule_id=cond.get("id"), document_id=d["document_id"],
                                  excerpt=f"{cond.get('kind')}={cond.get('value')}"))
    conf = mean(legs) if legs else 0.5
    if any(m["status"] == "REQUIRES_DS_INTERPRETATION" for m in matrix):
        conf = min(conf, 0.5)
    return SpecialistResult(outputs={"matrix": matrix}, confidence=round(conf, 3),
                            handover_reasons=[H.STATUTORY_DECISION_REQUIRED, *reasons], citations=cites)


class DsSupervisor(PoolSupervisor):
    pool = E.Pool.DIVISIONAL_SECRETARIAT
    supervisor_name = "ds_supervisor"
    always_statutory_handover = True

    def plan(self, job: JobModel) -> list[Specialist]:
        return [Specialist("entitlement_agent", "Verify LDO permit/grant entitlement & arrears", entitlement_agent),
                Specialist("conditions_agent", "Compare LDO conditions with the proposed house", conditions_agent)]

    def summarize(self, job, ctx):  # noqa: ANN001, ANN201
        ent, cond = ctx.prior["entitlement_agent"], ctx.prior["conditions_agent"]
        rec = ent.recommendation or "REQUEST_INFO"
        if rec == "CONFIRM_ENTITLEMENT" and any(m["status"] == "CONFLICT" for m in cond.outputs["matrix"]):
            rec = "REFUSE_ENTITLEMENT"
        summary = f"Entitlement: {ent.outputs['status']}. Conditions checked: {len(cond.outputs['matrix'])}."
        evidence = [{"document_id": c.document_id, "doc_type": "LDO", "excerpt_or_finding": c.excerpt}
                    for c in ent.citations + cond.citations if c.document_id]
        cited = [{"rule_id": m["condition_id"], "clause": f"{m.get('kind')}", "status": "PASS" if m["status"] == "COMPLIANT" else "CONFLICT"}
                 for m in cond.outputs["matrix"]]
        return rec, summary, E.Gate.DS_ENTITLEMENT.value, evidence, cited, "ENTITLEMENT_CHECK"
