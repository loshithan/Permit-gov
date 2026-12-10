"""Deterministic, configuration-driven RuleSet engine (Constitution II).

Nothing in this module knows any Sri Lankan statutory value: every threshold, fee tier,
setback, clearance trigger and timeline is read from the versioned per-authority RuleSet JSON.
Missing configuration is reported as MISSING / OUTSIDE_CONFIGURATION, never guessed.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

PLACEHOLDER = "PLACEHOLDER_CONFIRM_WITH_INSTITUTION"
REQUIRED_SECTIONS = (
    "checklist_matrix", "fee_formula", "zoning_setbacks", "height_coverage_limits",
    "uda_escalation_thresholds", "clearance_triggers", "sla_timelines_days",
    "confidence_thresholds", "permit_validity_config", "retention_policy",
)
REQUIRED_SLA_KEYS = ("clearance_response", "clearance_chase_interval", "max_chase_count", "la_decision",
                     "appeal_window_days")
LANGS = ("en", "si", "ta")


def checksum(config: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass
class Finding:
    rule_id: str
    clause: str
    required_value: Any
    proposed_value: Any
    status: str  # PASS | FAIL | CONFLICT | MISSING

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d


@dataclass
class FeeResult:
    ok: bool
    amount: Decimal | None
    clause: str | None
    breakdown: dict[str, Any]
    reason: str | None = None  # OUTSIDE_CONFIGURATION when ok is False


def validate_config(config: dict[str, Any]) -> list[str]:
    """Structural validation used before a RuleSet may be published."""
    errors: list[str] = []
    if not isinstance(config, dict):
        return ["config must be an object"]
    for sec in REQUIRED_SECTIONS:
        if sec not in config:
            errors.append(f"missing section: {sec}")
    sla = config.get("sla_timelines_days", {})
    for k in REQUIRED_SLA_KEYS:
        if isinstance(sla, dict) and k not in sla:
            errors.append(f"sla_timelines_days.{k} missing")
    cm = config.get("checklist_matrix", {})
    for land_type in ("private", "State permit", "State grant"):
        if isinstance(cm, dict) and land_type not in cm:
            errors.append(f"checklist_matrix.{land_type} missing")
    ct = config.get("confidence_thresholds", {})
    if isinstance(ct, dict):
        if "default" not in ct:
            errors.append("confidence_thresholds.default missing")
        for k, v in ct.items():
            if not isinstance(v, (int, float)) or not 0 <= v <= 1:
                errors.append(f"confidence_thresholds.{k} must be within 0..1")
    for i, trig in enumerate(config.get("clearance_triggers", []) or []):
        for k in ("id", "agency_code", "channel", "condition"):
            if k not in trig:
                errors.append(f"clearance_triggers[{i}].{k} missing")
    return errors


def to_confirm_items(config: dict[str, Any]) -> list[str]:
    """Paths that are absent or still tagged as placeholders ('To Confirm with Institution')."""
    out: list[str] = []
    for sec in REQUIRED_SECTIONS:
        if sec not in config:
            out.append(sec)

    def walk(node: Any, path: str) -> None:
        if node == PLACEHOLDER:
            out.append(path)
        elif isinstance(node, dict):
            for k, v in node.items():
                walk(v, f"{path}.{k}" if path else k)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{path}[{i}]")

    walk(config, "")
    return out


def diff_configs(old: dict[str, Any] | None, new: dict[str, Any]) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    old = old or {}
    for key in sorted(set(old) | set(new)):
        if old.get(key) != new.get(key):
            changes.append({"section": key, "change": "added" if key not in old else
                            "removed" if key not in new else "modified"})
    return changes


# ---------- condition evaluator (clearance triggers etc.) ----------
def _get(ctx: dict[str, Any], dotted: str) -> Any:
    cur: Any = ctx
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def eval_condition(cond: dict[str, Any], ctx: dict[str, Any]) -> bool:
    """cond: {"all":[...]} | {"any":[...]} | {"field": "...", "op": "gte", "value": 1}"""
    if "all" in cond:
        return all(eval_condition(c, ctx) for c in cond["all"])
    if "any" in cond:
        return any(eval_condition(c, ctx) for c in cond["any"])
    val = _get(ctx, cond["field"])
    op, ref = cond["op"], cond.get("value")
    if op == "truthy":
        return bool(val)
    if val is None:
        return False
    try:
        return {
            "eq": lambda: val == ref, "ne": lambda: val != ref,
            "gt": lambda: val > ref, "gte": lambda: val >= ref,
            "lt": lambda: val < ref, "lte": lambda: val <= ref,
            "in": lambda: val in ref, "contains": lambda: ref in val,  # type: ignore[operator]
        }[op]()
    except (KeyError, TypeError):
        return False


class RuleSetEngine:
    def __init__(self, config: dict[str, Any], version: str = "?"):
        self.c = config
        self.version = version

    # ----- slices / thresholds -----
    def slice(self, keys: list[str]) -> dict[str, Any]:
        return {k: self.c[k] for k in keys if k in self.c}

    def confidence_threshold(self, agent: str) -> float:
        ct = self.c.get("confidence_thresholds", {})
        return float(ct.get(agent, ct.get("default", 1.0)))  # unknown -> strictest

    def sla(self, key: str, default: Any = None) -> Any:
        return self.c.get("sla_timelines_days", {}).get(key, default)

    def permit_validity(self) -> dict[str, Any]:
        return self.c.get("permit_validity_config", {})

    # ----- checklist -----
    def checklist(self, land_type: str, lang: str, zone: str | None = None) -> dict[str, Any]:
        items_cfg = self.c.get("checklist_matrix", {}).get(land_type)
        if items_cfg is None:
            return {"items": [], "complete": False, "missing": [f"checklist_matrix.{land_type}"]}
        items = []
        for it in items_cfg:
            desc = it.get("description", {})
            items.append({
                "doc_type": it["doc_type"], "mandatory": bool(it.get("mandatory", True)),
                "description": desc.get(lang) or desc.get("en") or "",
                "clause": it.get("clause"),
            })
        fee_note = self.c.get("fee_formula", {}).get("explanation", {})
        return {"items": items, "complete": True, "missing": [],
                "fee_note": fee_note.get(lang) or fee_note.get("en") or ""}

    # ----- fee -----
    def fee(self, metrics: dict[str, Any]) -> FeeResult:
        ff = self.c.get("fee_formula")
        if not ff or not ff.get("categories"):
            return FeeResult(False, None, None, {}, "OUTSIDE_CONFIGURATION")
        area = metrics.get("floor_area_sqm")
        if area is None:
            return FeeResult(False, None, None, {}, "OUTSIDE_CONFIGURATION")
        for cat in ff["categories"]:
            lo, hi = cat.get("min_area_sqm", 0), cat.get("max_area_sqm")
            if area >= lo and (hi is None or area <= hi):
                amount = Decimal(str(cat.get("base", 0))) + Decimal(str(cat.get("per_sqm", 0))) * Decimal(str(area))
                if "min_fee" in ff:
                    amount = max(amount, Decimal(str(ff["min_fee"])))
                return FeeResult(True, amount.quantize(Decimal("0.01")), cat.get("clause"),
                                 {"category": cat.get("id"), "base": cat.get("base", 0),
                                  "per_sqm": cat.get("per_sqm", 0), "floor_area_sqm": area,
                                  "currency": ff.get("currency", "LKR")})
        return FeeResult(False, None, None, {"floor_area_sqm": area}, "OUTSIDE_CONFIGURATION")

    # ----- regulation check -----
    def check_regulations(self, zone: str | None, metrics: dict[str, Any]) -> list[Finding]:
        findings: list[Finding] = []
        zs = self.c.get("zoning_setbacks", {})
        hl = self.c.get("height_coverage_limits", {})
        z_set, z_lim = zs.get(zone or ""), hl.get(zone or "")
        if z_set is None:
            findings.append(Finding("zoning_setbacks", f"zone:{zone}", None, None, "MISSING"))
        else:
            sb = metrics.get("setbacks_m", {})
            for side in ("front", "rear", "left", "right"):
                rule_key = {"left": "side", "right": "side"}.get(side, side) + "_min_m"
                req = z_set.get(rule_key)
                rid = f"zoning_setbacks.{zone}.{rule_key}"
                clause = z_set.get("clause", rid)
                if req is None:
                    findings.append(Finding(rid, clause, None, sb.get(side), "MISSING"))
                elif sb.get(side) is None:
                    findings.append(Finding(rid, clause, req, None, "MISSING"))
                else:
                    findings.append(Finding(rid, clause, req, sb[side], "PASS" if sb[side] >= req else "FAIL"))
        if z_lim is None:
            findings.append(Finding("height_coverage_limits", f"zone:{zone}", None, None, "MISSING"))
        else:
            for metric, key, _op in (("height_m", "max_height_m", "le"), ("plot_coverage_pct", "max_coverage_pct", "le"),
                                    ("storeys", "max_storeys", "le"), ("far", "max_far", "le")):
                req = z_lim.get(key)
                if req is None:
                    continue  # optional limits are simply not configured
                rid = f"height_coverage_limits.{zone}.{key}"
                val = metrics.get(metric)
                if val is None:
                    findings.append(Finding(rid, z_lim.get("clause", rid), req, None, "MISSING"))
                else:
                    findings.append(Finding(rid, z_lim.get("clause", rid), req, val,
                                            "PASS" if val <= req else "FAIL"))
        return findings

    # ----- UDA thresholds -----
    def _threshold_hit(self, rule: dict[str, Any], metrics: dict[str, Any]) -> bool:
        mapping = {"floor_area_sqm_gte": "floor_area_sqm", "storeys_gte": "storeys", "height_m_gte": "height_m"}
        hit = False
        for key, metric in mapping.items():
            if key in rule and metrics.get(metric) is not None and metrics[metric] >= rule[key]:
                hit = True
        return hit

    def uda_direct(self, metrics: dict[str, Any]) -> tuple[bool, str | None]:
        rule = self.c.get("uda_escalation_thresholds", {}).get("direct_enforcement")
        if not rule:
            return False, None
        return self._threshold_hit(rule, metrics), rule.get("clause", "uda_escalation_thresholds.direct_enforcement")

    def uda_tier(self, metrics: dict[str, Any], reasons: list[str]) -> dict[str, Any]:
        tiers = self.c.get("uda_escalation_thresholds", {}).get("tiers", [])
        matched = [t for t in tiers if self._threshold_hit(t, metrics)]
        if len(matched) == 1:
            return {"tier": matched[0]["tier"], "clause": matched[0].get("clause"), "ambiguous": False}
        default = self.c.get("uda_escalation_thresholds", {}).get("default_tier")
        # ambiguous or unconfigured -> Director Enforcement confirms routing
        return {"tier": default or "DIRECTOR_ENFORCEMENT", "clause": None, "ambiguous": True}

    # ----- clearances -----
    def required_clearances(self, parcel: dict[str, Any], metrics: dict[str, Any]) -> list[dict[str, Any]]:
        ctx = {"parcel": parcel, "metrics": metrics}
        out = []
        for trig in self.c.get("clearance_triggers", []) or []:
            if eval_condition(trig["condition"], ctx):
                out.append({"trigger_rule_id": trig["id"], "agency_code": trig["agency_code"],
                            "channel": trig["channel"], "agency_email": trig.get("agency_email")})
        return out

    # ----- CoC deviations -----
    def coc_deviations(self, approved: dict[str, Any], as_built: dict[str, Any]) -> list[dict[str, Any]]:
        tol = self.c.get("coc_tolerances", {})
        devs: list[dict[str, Any]] = []
        tol_sb = tol.get("setback_m")
        for side in ("front", "rear", "left", "right"):
            a = approved.get("setbacks_m", {}).get(side)
            b = as_built.get("setbacks_m", {}).get(side)
            if a is None or b is None or tol_sb is None:
                continue
            delta = round(b - a, 3)
            if abs(delta) > tol_sb and delta < 0:
                devs.append({"clause": f"coc_tolerances.setback_m ({side})", "expected": a, "observed": b,
                             "delta": delta, "severity": "MAJOR"})
        tol_area = tol.get("floor_area_pct")
        a, b = approved.get("floor_area_sqm"), as_built.get("floor_area_sqm")
        if a and b is not None and tol_area is not None:
            pct = round((b - a) / a * 100, 3)
            if pct > tol_area:
                devs.append({"clause": "coc_tolerances.floor_area_pct", "expected": a, "observed": b,
                             "delta": pct, "severity": "MAJOR"})
        tol_h = tol.get("height_m")
        a, b = approved.get("height_m"), as_built.get("height_m")
        if a is not None and b is not None and tol_h is not None and b - a > tol_h:
            devs.append({"clause": "coc_tolerances.height_m", "expected": a, "observed": b,
                         "delta": round(b - a, 3), "severity": "MAJOR"})
        return devs

    def engineer_required(self, metrics: dict[str, Any]) -> bool:
        rule = self.c.get("signature_requirements", {}).get("engineer_required_when")
        return bool(rule) and eval_condition(rule, {"metrics": metrics})
