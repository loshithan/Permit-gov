"""Pool 1 - Intake (applicant-facing): checklist, completeness and plan pre-check specialists + supervisor."""
from __future__ import annotations

import hashlib
import re
from statistics import mean
from typing import Any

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
DISCREPANCY_TOLERANCE = 0.05  # plan_precheck: >5% drawing-vs-declared discrepancy penalises confidence


def _norm(v: Any) -> str:
    return re.sub(r"\W+", "", str(v or "")).upper()


def _flatten(m: dict[str, Any], prefix: str = "") -> dict[str, float]:
    out: dict[str, float] = {}
    for k, v in (m or {}).items():
        if isinstance(v, dict):
            out.update(_flatten(v, f"{prefix}{k}."))
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out[f"{prefix}{k}"] = float(v)
    return out


def document_checklist_agent(ctx: PoolContext) -> SpecialistResult:
    sl = ctx.slice
    cl = ctx.engine.checklist(sl["land_type"], sl.get("preferred_language", "en"), sl.get("zone"))
    zone_known = sl.get("zone") in ctx.engine.c.get("zoning_setbacks", {}) if ctx.engine.c.get("zoning_setbacks") else False
    conf = 1.0 if cl["complete"] and zone_known else 0.4
    reasons = [] if conf == 1.0 else [H.OUTSIDE_CONFIGURATION]
    return SpecialistResult(
        outputs={"checklist": cl["items"], "fee_note": cl.get("fee_note", ""), "missing_rules": cl["missing"],
                 "ruleset_version": ctx.job.ruleset_version,
                 "pending_institution_confirmation": [] if zone_known else [f"zone:{sl.get('zone')}"]},
        confidence=conf, handover_reasons=reasons,
        citations=[Citation(rule_id=f"checklist_matrix.{sl['land_type']}", clause=f"RuleSet {ctx.job.ruleset_version}")],
        inputs={"land_type": sl["land_type"], "lang": sl.get("preferred_language")})


def completeness_agent(ctx: PoolContext) -> SpecialistResult:
    sl = ctx.slice
    ident = sl.get("identity", {})
    parcel = sl.get("parcel", {})
    checklist = ctx.engine.checklist(sl["land_type"], "en")["items"]
    required = [i["doc_type"] for i in checklist if i["mandatory"]]
    present = {d["doc_type"] for d in sl["document_refs"]}
    missing = [t for t in required if t not in present]
    docs_out, scores, reasons, cites = [], [], [], []
    critical_bad = False
    for d in sl["document_refs"]:
        raw = ctx.read(d["drive_file_id"])
        issues: list[str] = []
        status = "VERIFIED"
        if hashlib.sha256(raw).hexdigest() != d["sha256"]:
            status, issues = "TAMPER_SUSPECTED", ["stored file hash differs from upload hash"]
        ex = ctx.extractor.inspect_document(raw, d.get("mime_type", "application/pdf"), d["doc_type"])
        f = ex.get("fields", {}) or {}
        leg = float(ex.get("legibility", 0))
        if ex.get("tamper"):
            status, issues = "TAMPER_SUSPECTED", issues + ["visual alteration signals"]
        checks = [("owner_name", ident.get("full_name"), "applicant name"),
                  ("nic", ident.get("nic"), "NIC"),
                  ("survey_plan_no", parcel.get("survey_plan_no"), "survey plan no"),
                  ("lot_no", parcel.get("lot_no"), "lot no"),
                  ("deed_no", parcel.get("deed_or_instrument_no"), "deed/instrument no")]
        for key, declared, label in checks:
            if f.get(key) and declared and _norm(f[key]) != _norm(declared):
                status = "MISMATCH" if status == "VERIFIED" else status
                issues.append(f"{label} mismatch")
                if key in {"nic", "survey_plan_no", "deed_no"}:
                    critical_bad = True
        if leg < 0.5 and status == "VERIFIED":
            status, issues = "UNREADABLE", ["low legibility"]
        if d["doc_type"] in {"SURVEY_PLAN", "DEED", "LDO_PERMIT", "LDO_GRANT", "APPLICANT_ID"} and leg < 0.5:
            critical_bad = True
        if status in {"TAMPER_SUSPECTED", "MISMATCH"}:
            reasons.append(H.SUSPECTED_TAMPERING_OR_IDENTITY_MISMATCH)
        scores.append(leg if status == "VERIFIED" else min(leg, 0.5))
        docs_out.append({"document_id": d["document_id"], "doc_type": d["doc_type"], "status": status,
                         "legibility": leg, "issues": issues})
        if issues:
            cites.append(Citation(document_id=d["document_id"], excerpt="; ".join(issues)))
    conf = mean(scores) if scores else 1.0
    if critical_bad:
        conf = min(conf, 0.5)
    tamper = any(d["status"] in {"TAMPER_SUSPECTED", "MISMATCH"} for d in docs_out)
    ready = not missing and not tamper and all(d["status"] == "VERIFIED" for d in docs_out)
    return SpecialistResult(
        outputs={"documents": docs_out, "missing": missing, "ready": ready, "tamper_or_mismatch": tamper},
        confidence=round(conf, 3), handover_reasons=list(dict.fromkeys(reasons)), citations=cites,
        inputs={"document_ids": [d["document_id"] for d in sl["document_refs"]]})


def plan_precheck_agent(ctx: PoolContext) -> SpecialistResult:
    sl = ctx.slice
    zone = sl.get("zone")
    drawings = [d for d in sl.get("drawings", []) if d["kind"] != "AS_BUILT"]
    findings_all: list[dict[str, Any]] = []
    confs, flags, cites = [], [], []
    uda_direct, uda_clause = False, None
    for d in drawings:
        declared = d.get("declared_metrics", {})
        raw = ctx.read(d["drive_file_id"]) if d.get("drive_file_id") else b""
        ex = ctx.extractor.extract_drawing_metrics(raw, "application/pdf")
        extracted = ex.get("metrics")
        conf = 1.0
        if extracted is None:
            conf = 0.6
            flags.append({"drawing_id": d["drawing_id"], "flag": "METRICS_NOT_EXTRACTABLE"})
        else:
            a, b = _flatten(declared), _flatten(extracted)
            worst = 0.0
            for k, v in a.items():
                if k in b and v:
                    worst = max(worst, abs(b[k] - v) / abs(v))
            if worst > DISCREPANCY_TOLERANCE:
                conf = 0.5
                flags.append({"drawing_id": d["drawing_id"], "flag": "DRAWING_DECLARED_DISCREPANCY",
                              "max_relative_delta": round(worst, 3)})
        if not ex.get("resolution_ok", True) or not ex.get("scale_bar", True):
            conf = min(conf, 0.6)
            flags.append({"drawing_id": d["drawing_id"], "flag": "LOW_RESOLUTION_OR_NO_SCALE_BAR"})
        confs.append(conf)
        fs = ctx.engine.check_regulations(zone, declared)
        findings_all += [{**f.as_dict(), "drawing_id": d["drawing_id"]} for f in fs]
        direct, clause = ctx.engine.uda_direct(declared)
        if direct:
            uda_direct, uda_clause = True, clause
        cites += [Citation(rule_id=f.rule_id, clause=f.clause) for f in fs if f.status != "PASS"]
    if not drawings:
        confs.append(1.0)
    if any(f["status"] == "FAIL" for f in findings_all):
        status = "LIKELY_NON_COMPLIANCE"
    elif not drawings or any(f["status"] in {"MISSING", "CONFLICT"} for f in findings_all):
        status = "UNVERIFIED"
    else:
        status = "PASS"
    reasons = [H.RULE_CONFLICT_OR_MISSING] if any(f["status"] in {"MISSING", "CONFLICT"} for f in findings_all) else []
    return SpecialistResult(
        outputs={"status": status, "findings": findings_all, "discrepancy_flags": flags,
                 "direct_uda_enforcement": uda_direct, "uda_clause": uda_clause,
                 "advisory_only": "Advisory pre-check only - not an approval."},
        confidence=combine_confidence(*confs), handover_reasons=reasons, citations=cites,
        inputs={"drawing_ids": [d["drawing_id"] for d in drawings]})


class IntakeSupervisor(PoolSupervisor):
    pool = E.Pool.INTAKE
    supervisor_name = "intake_supervisor"

    def plan(self, job: JobModel) -> list[Specialist]:
        if job.task_type == E.TaskType.GENERATE_CHECKLIST:
            return [Specialist("document_checklist_agent", "Localised document checklist from RuleSet", document_checklist_agent)]
        return [Specialist("completeness_agent", "Verify document bundle completeness & identity consistency", completeness_agent),
                Specialist("plan_precheck_agent", "Advisory pre-check of drawings against RuleSet", plan_precheck_agent)]

    def summarize(self, job, ctx):  # noqa: ANN001, ANN201
        if job.task_type == E.TaskType.GENERATE_CHECKLIST:
            return "READY_TO_SUBMIT", "Checklist generated from RuleSet.", None, [], [], "DRAFT"
        comp, plan = ctx.prior["completeness_agent"].outputs, ctx.prior["plan_precheck_agent"].outputs
        bits = []
        if comp["missing"]:
            bits.append(f"missing documents: {', '.join(comp['missing'])}")
        if comp["tamper_or_mismatch"]:
            bits.append("document mismatch / tamper signals")
        bits.append(f"plan pre-check: {plan['status']}")
        rec = "READY_TO_SUBMIT" if comp["ready"] and plan["status"] == "PASS" else "FIX_ISSUES"
        evidence = [{"document_id": d["document_id"], "doc_type": d["doc_type"],
                     "excerpt_or_finding": f"{d['status']}: {'; '.join(d['issues']) or 'ok'}"} for d in comp["documents"]]
        cited = [{"rule_id": f["rule_id"], "clause": f["clause"], "status": f["status"]} for f in plan["findings"]]
        return rec, "Intake pre-check: " + "; ".join(bits), None, evidence, cited, "DRAFT"
