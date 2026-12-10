"""Sample *configurable* seed data.

!!! Every statutory-looking value below is a TEST FIXTURE, tagged PLACEHOLDER_CONFIRM_WITH_INSTITUTION.
!!! They are NOT Sri Lankan regulations. Real values MUST be supplied by each Local Authority / UDA
!!! (see "To Confirm with Institution" register in specs/001-sl-house-permit-system/spec.md).

Run:  uv run python -m src.domain.seed_sample_ruleset
"""
from __future__ import annotations

import copy
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import clock
from . import enums as E
from . import models as M
from .ruleset_engine import PLACEHOLDER, checksum

_DESC = {
    "APPLICATION_FORM": ("Completed application form", "සම්පූර්ණ කළ අයදුම්පත", "பூர்த்தி செய்யப்பட்ட விண்ணப்பப் படிவம்"),
    "SURVEY_PLAN": ("Approved survey plan", "අනුමත සමීක්ෂණ සැලැස්ම", "அங்கீகரிக்கப்பட்ட அளவீட்டு வரைபடம்"),
    "DEED": ("Title deed", "ඔප්පුව", "உரிமைப் பத்திரம்"),
    "LDO_PERMIT": ("LDO permit", "ඉඩම් සංවර්ධන ආඥාපනත් බලපත්‍රය", "காணி அபிவிருத்தி அனுமதிப்பத்திரம்"),
    "LDO_GRANT": ("LDO grant", "ඉඩම් සංවර්ධන ආඥාපනත් ප්‍රදානය", "காணி அபிவிருத்தி மானியம்"),
    "APPLICANT_ID": ("Applicant ID", "අයදුම්කරුගේ අනන්‍යතා ලේඛනය", "விண்ணப்பதாரர் அடையாள ஆவணம்"),
    "RATES_RECEIPT": ("Rates receipt", "වරිපනම් රිසිට්පත", "வரி இரசீது"),
    "LOCATION_SKETCH": ("Location sketch", "ස්ථාන සටහන", "இருப்பிட வரைபடம்"),
    "DECLARATION": ("Signed declaration", "අත්සන් කළ ප්‍රකාශය", "கையொப்பமிட்ட உறுதிமொழி"),
}


def _items(types: list[str]) -> list[dict[str, Any]]:
    return [{"doc_type": t, "mandatory": True, "clause": f"checklist_matrix.{t}",
             "description": dict(zip(("en", "si", "ta"), _DESC[t], strict=True))} for t in types]


def sample_config(variant: str = "A") -> dict[str, Any]:
    """variant A / B differ in every parameter to prove zero-code multi-authority onboarding (SC-003)."""
    v = {"A": dict(base=1, per=1, front=3.0, rear=2.0, side=1.0, cov=60, h=11, ft=300, tol=0.05, valid=365,
                   cl_area=150, uda_area=500),
         "B": dict(base=2, per=2, front=4.5, rear=3.0, side=1.5, cov=50, h=9, ft=200, tol=0.10, valid=730,
                   cl_area=100, uda_area=350)}[variant]
    zone = "RES-1"
    common = ["APPLICATION_FORM", "SURVEY_PLAN", "APPLICANT_ID", "RATES_RECEIPT", "LOCATION_SKETCH", "DECLARATION"]
    return {
        "_meta": {"status": PLACEHOLDER, "note": "Test fixture. Replace with institution-confirmed values."},
        "checklist_matrix": {
            "private": _items(common[:2] + ["DEED"] + common[2:]),
            "State permit": _items(common[:2] + ["LDO_PERMIT"] + common[2:]),
            "State grant": _items(common[:2] + ["LDO_GRANT"] + common[2:]),
        },
        "fee_formula": {
            "currency": "LKR",
            "explanation": {"en": "Fee = base + rate x floor area (placeholder formula)",
                            "si": "ගාස්තුව = මූලික + අනුපාතය x මහල් වර්ගඵලය (තාවකාලික සූත්‍රය)",
                            "ta": "கட்டணம் = அடிப்படை + வீதம் x தரைப் பரப்பு (தற்காலிக சூத்திரம்)"},
            "categories": [{"id": "RESIDENTIAL_STD", "min_area_sqm": 0, "max_area_sqm": v["ft"] * 10,
                            "base": v["base"] * 1000, "per_sqm": v["per"] * 10, "clause": f"fee_formula.RESIDENTIAL_STD.{variant}"}],
        },
        "zoning_setbacks": {zone: {"front_min_m": v["front"], "rear_min_m": v["rear"], "side_min_m": v["side"],
                                   "clause": f"zoning_setbacks.{zone}"}},
        "height_coverage_limits": {zone: {"max_height_m": v["h"], "max_coverage_pct": v["cov"],
                                          "clause": f"height_coverage_limits.{zone}"}},
        "uda_escalation_thresholds": {
            "direct_enforcement": {"floor_area_sqm_gte": v["uda_area"], "clause": "uda_escalation_thresholds.direct_enforcement"},
            "tiers": [{"tier": "DIRECTOR_ENFORCEMENT", "floor_area_sqm_gte": v["uda_area"] // 2,
                       "clause": "uda_escalation_thresholds.tiers[0]"}],
            "default_tier": "DIRECTOR_ENFORCEMENT",
        },
        "clearance_triggers": [{
            "id": "CLR-FIRE-1", "agency_code": "FIRE", "channel": "MANUAL_EMAIL_FALLBACK",
            "agency_email": "fire-clearance@example.invalid",
            "condition": {"field": "metrics.floor_area_sqm", "op": "gte", "value": v["cl_area"]},
        }],
        "sla_timelines_days": {
            "completeness": 3, "ds_entitlement": 14, "clearance_response": 14, "clearance_chase_interval": 5,
            "max_chase_count": 3, "la_decision": 21, "coc_inspection": 14,
            "appeal_window_days": 30, "renewal_grace_days": 30, "expiry_reminder_days": [60, 30, 7],
        },
        "confidence_thresholds": {"default": 0.7, "completeness_agent": 0.75, "plan_precheck_agent": 0.7,
                                  "regulation_agent": 0.8},
        "permit_validity_config": {"base_validity_days": v["valid"], "max_total_extension_months": 24,
                                   "work_started_required": True},
        "retention_policy": {"active_case_retention_years": 7, "rejected_case_anonymize_after_days": 90,
                             "audit_log_immutable_years": 10},
        "coc_tolerances": {"setback_m": v["tol"], "floor_area_pct": 5, "height_m": 0.3},
        "signature_requirements": {"engineer_required_when": {"field": "metrics.storeys", "op": "gte", "value": 2}},
        "ldo_condition_rules": [{"id": "LDO-USE-1", "kind": "use", "allowed_values": ["residential"]}],
    }


def seed(session: Session) -> dict[str, Any]:
    """Idempotent seed of authorities, officers, and two RuleSets (pilot LA + second LA)."""
    def get_or_create(model, where: dict[str, Any], **vals):  # noqa: ANN001
        obj = session.scalars(select(model).filter_by(**where)).first()
        if obj is None:
            obj = model(**where, **vals)
            session.add(obj)
            session.flush()
        return obj

    uda = get_or_create(M.Authority, {"code": "UDA-WP"}, name_en="Urban Development Authority (Western)",
                        name_si="නාගරික සංවර්ධන අධිකාරිය", name_ta="நகர அபிவிருத்தி அதிகாரசபை",
                        institution_type=E.InstitutionType.UDA)
    ds = get_or_create(M.Authority, {"code": "DS-THIM"}, name_en="Divisional Secretariat (Sample)",
                       name_si="ප්‍රාදේශීය ලේකම් කාර්යාලය", name_ta="பிரதேச செயலகம்",
                       institution_type=E.InstitutionType.DIVISIONAL_SECRETARIAT)
    la1 = get_or_create(M.Authority, {"code": "LA-PILOT-MC"}, name_en="Pilot Municipal Council",
                        name_si="නියමු මහ නගර සභාව", name_ta="முன்னோடி மாநகர சபை",
                        institution_type=E.InstitutionType.MUNICIPAL_COUNCIL, uda_authority_id=uda.id)
    la2 = get_or_create(M.Authority, {"code": "LA-SECOND-UC"}, name_en="Second Urban Council",
                        name_si="දෙවන නගර සභාව", name_ta="இரண்டாவது நகர சபை",
                        institution_type=E.InstitutionType.URBAN_COUNCIL, uda_authority_id=uda.id)
    officers = [
        ("ds.officer@example.lk", "DS Land Officer", E.Role.DS_LAND_OFFICER, ds),
        ("la.tech@example.lk", "LA Technical Officer", E.Role.LA_TECHNICAL_OFFICER, la1),
        ("la.auth@example.lk", "LA Authorised Officer", E.Role.LA_AUTHORISED_OFFICER, la1),
        ("coc.inspector@example.lk", "CoC Inspector", E.Role.COC_INSPECTOR, la1),
        ("la.admin@example.lk", "LA RuleSet Admin", E.Role.LA_RULESET_ADMIN, la1),
        ("uda.director@example.lk", "UDA Director Enforcement", E.Role.UDA_DIRECTOR, uda),
        ("la2.auth@example.lk", "LA2 Authorised Officer", E.Role.LA_AUTHORISED_OFFICER, la2),
        ("la2.tech@example.lk", "LA2 Technical Officer", E.Role.LA_TECHNICAL_OFFICER, la2),
        ("la2.admin@example.lk", "LA2 RuleSet Admin", E.Role.LA_RULESET_ADMIN, la2),
        ("clearance.fire@example.lk", "Fire Service Clearance Officer", E.Role.CLEARANCE_OFFICER, None),
    ]
    accounts = {}
    for email, name, role, auth in officers:
        accounts[email] = get_or_create(M.OfficerAccount, {"email": email}, full_name=name, role=role,
                                        authority_id=auth.id if auth else None)
    rulesets = {}
    for auth, variant, version in ((la1, "A", "2026.1.0"), (la2, "B", "2026.1.0")):
        cfg = sample_config(variant)
        rs = session.scalars(select(M.RuleSet).filter_by(authority_id=auth.id, version=version)).first()
        if rs is None:
            rs = M.RuleSet(authority_id=auth.id, version=version, status=E.RuleSetStatus.PUBLISHED,
                           effective_from=clock.now() - timedelta(days=1), config_json=cfg,
                           checksum_sha256=checksum(cfg), published_by=accounts["la.admin@example.lk"].id)
            session.add(rs)
            session.flush()
        rulesets[auth.code] = rs
    return {"authorities": {a.code: a for a in (uda, ds, la1, la2)}, "officers": accounts, "rulesets": rulesets}


def second_authority_config() -> dict[str, Any]:
    return copy.deepcopy(sample_config("B"))


if __name__ == "__main__":
    from .. import db

    db.init_engine(create_schema=False)
    with db.session_scope() as s:
        out = seed(s)
        print("Seeded:", sorted(out["authorities"]))
