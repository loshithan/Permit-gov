"""Pool 5 - Conformity (after construction): as-built comparison and certificate/deviation draft."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from ... import clock
from ...domain import enums as E
from ...locales.renderer import LANGS
from ..common.base_supervisor import (
    PoolContext,
    PoolSupervisor,
    Specialist,
    SpecialistResult,
    combine_confidence,
)
from ..common.contracts import Citation, JobModel

H = E.HandoverReason


def as_built_comparison_agent(ctx: PoolContext) -> SpecialistResult:
    sl = ctx.slice
    approved = sl.get("approved_metrics", {})
    legs: list[Any] = []
    as_built: dict[str, Any] = {}
    for d in sl.get("drawings", []):
        if d["kind"] != "AS_BUILT":
            continue
        ex = ctx.extractor.extract_drawing_metrics(ctx.read(d["drive_file_id"]), "application/pdf")
        m = ex.get("metrics") or d.get("declared_metrics", {})
        as_built = {**as_built, **m}
        legs.append(1.0 if ex.get("metrics") else 0.6)
    if not as_built:
        return SpecialistResult({"variance": [], "deviations": [], "note": "no as-built drawing"}, 0.3,
                                handover_reasons=[H.SITE_INSPECTION_REQUIRED, H.OUTSIDE_CONFIGURATION])
    devs = ctx.engine.coc_deviations(approved, as_built)
    variance = [{"item": k, "approved_spec": approved.get(k), "as_built_observed": as_built.get(k)}
                for k in ("floor_area_sqm", "height_m", "storeys")]
    for side in ("front", "rear", "left", "right"):
        variance.append({"item": f"setback.{side}", "approved_spec": approved.get("setbacks_m", {}).get(side),
                         "as_built_observed": as_built.get("setbacks_m", {}).get(side)})
    photos = [d for d in sl["document_refs"] if d["doc_type"] == "AS_BUILT_PHOTO"]
    conf = combine_confidence(*legs, consistency_penalty=1.0 if photos else 0.85)
    slots = ctx.workspace.find_slots(sl.get("coc_inspector_email", "coc@example.invalid"), clock.now() + timedelta(days=1), 2)
    return SpecialistResult(
        outputs={"variance": variance, "deviations": devs, "as_built_metrics": as_built,
                 "permit_conditions": sl.get("permit_conditions", []),
                 "proposed_slots": [{"start": s.start.isoformat(), "end": s.end.isoformat()} for s in slots],
                 "note": "Comparison only - on-site CoC Inspector verification required."},
        confidence=conf, handover_reasons=[H.SITE_INSPECTION_REQUIRED],
        citations=[Citation(rule_id="coc_tolerances", clause=d["clause"]) for d in devs])


def certificate_draft_agent(ctx: PoolContext) -> SpecialistResult:
    sl = ctx.slice
    lang = sl.get("preferred_language", "en")
    assert lang in LANGS
    if sl.get("stage") == "DRAFT_CERTIFICATE":
        devs = sl.get("inspector_deviations", [])
    else:
        devs = ctx.prior["as_built_comparison_agent"].outputs["deviations"]
    kind = "DEVIATION_NOTICE_DRAFT" if devs else "COC_DRAFT"
    lines = [f"{d['clause']}: expected {d['expected']}, observed {d['observed']}" for d in devs]
    body = f"DRAFT - NOT SIGNED ({kind})\nCase {sl.get('case_ref')}\nLanguage: {lang}\n" + "\n".join(lines)
    doc_id = ctx.workspace.create_doc_draft(f"{kind} {sl.get('case_ref')}", body, kind.lower())
    return SpecialistResult(outputs={"draft_kind": kind, "draft_doc_id": doc_id, "deviation_lines": lines},
                            confidence=1.0, handover_reasons=[H.STATUTORY_DECISION_REQUIRED],
                            recommendation="REFUSE_COC" if devs else "ISSUE_COC")


class ConformitySupervisor(PoolSupervisor):
    pool = E.Pool.CONFORMITY
    supervisor_name = "conformity_supervisor"
    always_statutory_handover = True

    def plan(self, job: JobModel) -> list[Specialist]:
        cmp_ = Specialist("as_built_comparison_agent", "Compare as-built evidence with approved plans", as_built_comparison_agent)
        cert = Specialist("certificate_draft_agent", "Draft CoC or trilingual deviation notice", certificate_draft_agent)
        return [cert] if job.scoped_case_slice.get("stage") == "DRAFT_CERTIFICATE" else [cmp_, cert]

    def summarize(self, job, ctx):  # noqa: ANN001, ANN201
        cert = ctx.prior["certificate_draft_agent"]
        if job.scoped_case_slice.get("stage") == "DRAFT_CERTIFICATE":
            return cert.recommendation, f"{cert.outputs['draft_kind']} prepared from inspector findings.", \
                E.Gate.COC_INSPECTION.value, [], [], "COC_INSPECTION"
        cmp_ = ctx.prior["as_built_comparison_agent"].outputs
        devs = cmp_["deviations"]
        cited = [{"rule_id": "coc_tolerances", "clause": d["clause"], "status": "FAIL"} for d in devs]
        evidence = [{"document_id": None, "doc_type": "VARIANCE_MATRIX", "excerpt_or_finding": f"{len(devs)} deviation(s) beyond tolerance"}]
        return cert.recommendation, f"As-built comparison: {len(devs)} deviation(s) beyond configured tolerance.", \
            E.Gate.COC_INSPECTION.value, evidence, cited, "COC_INSPECTION"
