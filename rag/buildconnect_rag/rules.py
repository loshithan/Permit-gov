"""Persisted, deterministic checks for explicitly sourced regulatory rules."""
from __future__ import annotations

import json
import os
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, model_validator

from .schemas import Category, Status


class RuleKind(str, Enum):
    NUMERIC = "numeric"
    CLEARANCE = "clearance"


class RuleMetric(str, Enum):
    BUILDING_HEIGHT_M = "building_height_m"
    FLOOR_AREA_SQM = "floor_area_sqm"
    NUMBER_OF_FLOORS = "number_of_floors"
    ROAD_WIDTH_M = "road_width_m"
    FRONT_SETBACK_M = "front_setback_m"
    REAR_SETBACK_M = "rear_setback_m"
    SIDE_SETBACK_M = "side_setback_m"
    FAR = "far"
    PLOT_COVERAGE_PCT = "plot_coverage_pct"
    ROOM_WIDTH_M = "room_width_m"
    ROOM_AREA_SQM = "room_area_sqm"


class RuleOperator(str, Enum):
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    EQ = "eq"
    RANGE = "range"


class ConditionOperator(str, Enum):
    EQ = "eq"
    NE = "ne"
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    IN = "in"
    ALL = "all"
    ANY = "any"


class RuleCondition(BaseModel):
    operator: ConditionOperator
    field: str | None = None
    expected: Any = None
    children: list[RuleCondition] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_shape(self) -> RuleCondition:
        if self.operator in {ConditionOperator.ALL, ConditionOperator.ANY}:
            if not self.children or self.field is not None:
                raise ValueError("all/any conditions require children and no field")
        elif not self.field or self.children:
            raise ValueError("comparison conditions require a field and no children")
        return self


class StructuredRule(BaseModel):
    rule_id: str
    name: str
    kind: RuleKind
    category: Category
    authority: str
    jurisdiction: str
    document_title: str
    source_url: str
    section_number: str
    page_number: int
    version: str
    effective_date: date | None = None
    verification_status: Status = Status.UNVERIFIED
    verified_by: str | None = None
    verified_on: date | None = None
    metric: RuleMetric | None = None
    operator: RuleOperator | None = None
    threshold: Decimal | None = None
    upper_threshold: Decimal | None = None
    lower_inclusive: bool | None = None
    upper_inclusive: bool | None = None
    unit: str | None = None
    condition: RuleCondition | None = None
    requirement: str | None = None

    @model_validator(mode="after")
    def valid_rule(self) -> StructuredRule:
        if not self.source_url.strip() or not self.document_title.strip() or not self.section_number.strip():
            raise ValueError("rules require a titled source, URL, and section reference")
        if self.page_number < 1:
            raise ValueError("page_number must be positive")
        if self.verification_status == Status.VERIFIED and not (self.verified_by and self.verified_on):
            raise ValueError("verified rules need verified_by and verified_on")
        if self.kind == RuleKind.NUMERIC:
            if self.metric is None or self.operator is None or self.threshold is None:
                raise ValueError("numeric rules need a metric, operator, and threshold")
            if self.operator == RuleOperator.RANGE:
                if self.upper_threshold is None or self.upper_threshold < self.threshold:
                    raise ValueError("range rules need an upper threshold not below the lower threshold")
                if self.lower_inclusive is None or self.upper_inclusive is None:
                    raise ValueError("range rules must specify endpoint inclusivity")
            elif any(value is not None for value in (
                self.upper_threshold, self.lower_inclusive, self.upper_inclusive
            )):
                raise ValueError("range endpoint fields are only valid for range rules")
            if self.condition is not None or self.requirement is not None:
                raise ValueError("numeric rules cannot define clearance conditions")
        else:
            if self.condition is None or not self.requirement:
                raise ValueError("clearance rules need a condition and requirement")
            if any(value is not None for value in (self.metric, self.operator, self.threshold, self.upper_threshold)):
                raise ValueError("clearance rules cannot define numeric thresholds")
        return self


class RuleCheckStatus(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    MISSING = "missing"
    INVALID_INPUT = "invalid_input"
    UNVERIFIED = "unverified"
    REQUIRED = "required"
    NOT_REQUIRED = "not_required"


class RuleCheckResult(BaseModel):
    rule_id: str
    name: str
    status: RuleCheckStatus
    observed_value: str | None
    required_value: str | None
    unit: str | None
    document_title: str
    authority: str
    jurisdiction: str
    section_number: str
    page_number: int
    source_url: str
    verification_status: Status


class RuleCheckReport(BaseModel):
    results: list[RuleCheckResult]
    insufficient_evidence: bool


def _read_field(source: dict[str, Any], dotted_field: str) -> Any:
    value: Any = source
    for part in dotted_field.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def _as_decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _check_condition(condition: RuleCondition, context: dict[str, Any]) -> bool | None:
    if condition.operator in {ConditionOperator.ALL, ConditionOperator.ANY}:
        values = [_check_condition(child, context) for child in condition.children]
        if condition.operator == ConditionOperator.ALL:
            if False in values:
                return False
            return True if all(value is True for value in values) else None
        if True in values:
            return True
        return False if all(value is False for value in values) else None

    actual = _read_field(context, condition.field or "")
    if actual is None:
        return None
    expected = condition.expected
    if condition.operator == ConditionOperator.EQ:
        return actual == expected
    if condition.operator == ConditionOperator.NE:
        return actual != expected
    if condition.operator == ConditionOperator.IN:
        return actual in expected if isinstance(expected, (list, tuple, set)) else None
    actual_number, expected_number = _as_decimal(actual), _as_decimal(expected)
    if actual_number is None or expected_number is None:
        return None
    return {
        ConditionOperator.GT: actual_number > expected_number,
        ConditionOperator.GTE: actual_number >= expected_number,
        ConditionOperator.LT: actual_number < expected_number,
        ConditionOperator.LTE: actual_number <= expected_number,
    }[condition.operator]


def check_rule(rule: StructuredRule, metrics: dict[str, Any], context: dict[str, Any] | None = None) -> RuleCheckResult:
    observed: str | None = None
    required: str | None = None
    status: RuleCheckStatus

    if rule.verification_status != Status.VERIFIED:
        status = RuleCheckStatus.UNVERIFIED
    elif rule.kind == RuleKind.CLEARANCE:
        assert rule.condition is not None
        condition = _check_condition(rule.condition, {**(context or {}), **metrics})
        if condition is None:
            status = RuleCheckStatus.MISSING
        else:
            status = RuleCheckStatus.REQUIRED if condition else RuleCheckStatus.NOT_REQUIRED
            required = rule.requirement
    else:
        assert rule.metric is not None
        raw_value = metrics.get(rule.metric.value)
        if raw_value is None:
            status = RuleCheckStatus.MISSING
        else:
            actual = _as_decimal(raw_value)
            if actual is None:
                status = RuleCheckStatus.INVALID_INPUT
            else:
                assert rule.threshold is not None and rule.operator is not None
                observed = str(actual)
                lower = rule.threshold
                upper = rule.upper_threshold
                if rule.operator == RuleOperator.RANGE:
                    assert upper is not None and rule.lower_inclusive is not None
                    assert rule.upper_inclusive is not None
                    left = "[" if rule.lower_inclusive else "("
                    right = "]" if rule.upper_inclusive else ")"
                    required = f"{left}{lower}, {upper}{right} {rule.unit or ''}".strip()
                else:
                    required = f"{rule.operator.value} {lower} {rule.unit or ''}".strip()
                if rule.operator == RuleOperator.GT:
                    passes = actual > lower
                elif rule.operator == RuleOperator.GTE:
                    passes = actual >= lower
                elif rule.operator == RuleOperator.LT:
                    passes = actual < lower
                elif rule.operator == RuleOperator.LTE:
                    passes = actual <= lower
                elif rule.operator == RuleOperator.EQ:
                    passes = actual == lower
                else:
                    assert upper is not None and rule.lower_inclusive is not None
                    assert rule.upper_inclusive is not None
                    above_lower = actual >= lower if rule.lower_inclusive else actual > lower
                    below_upper = actual <= upper if rule.upper_inclusive else actual < upper
                    passes = above_lower and below_upper
                status = RuleCheckStatus.PASS if passes else RuleCheckStatus.FAIL

    return RuleCheckResult(
        rule_id=rule.rule_id,
        name=rule.name,
        status=status,
        observed_value=observed,
        required_value=required,
        unit=rule.unit,
        document_title=rule.document_title,
        authority=rule.authority,
        jurisdiction=rule.jurisdiction,
        section_number=rule.section_number,
        page_number=rule.page_number,
        source_url=rule.source_url,
        verification_status=rule.verification_status,
    )


class RuleRepository:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path is not None else None
        self._rules: dict[str, StructuredRule] = {}
        if self.path is not None and self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for record in data:
                rule = StructuredRule.model_validate(record)
                if rule.rule_id in self._rules:
                    raise ValueError(f"duplicate rule_id in repository: {rule.rule_id}")
                self._rules[rule.rule_id] = rule

    def add(self, rule: StructuredRule) -> None:
        if rule.rule_id in self._rules:
            raise ValueError(f"rule already exists: {rule.rule_id}")
        self._rules[rule.rule_id] = rule
        self._save()

    def find(
        self,
        category: Category | str | None = None,
        jurisdiction: str | None = None,
        authority: str | None = None,
        rule_ids: set[str] | None = None,
    ) -> list[StructuredRule]:
        category_value = category.value if isinstance(category, Category) else category
        return [
            rule for rule in self._rules.values()
            if rule.verification_status != Status.SUPERSEDED
            and (category_value is None or rule.category.value == category_value)
            and (jurisdiction is None or rule.jurisdiction == jurisdiction)
            and (authority is None or rule.authority == authority)
            and (rule_ids is None or rule.rule_id in rule_ids)
        ]

    def _save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        records = [rule.model_dump(mode="json") for rule in self._rules.values()]
        temp_path.write_text(json.dumps(records, indent=2), encoding="utf-8")
        temp_path.replace(self.path)


def check_regulatory_rules(
    metrics: dict[str, Any],
    category: Category | str | None = None,
    jurisdiction: str | None = None,
    authority: str | None = None,
    rule_ids: set[str] | None = None,
    context: dict[str, Any] | None = None,
    repository: RuleRepository | None = None,
) -> dict[str, object]:
    """Evaluate only loaded, source-linked rules; missing values are never zero."""
    if repository is None:
        path = os.getenv("BUILDCONNECT_RAG_RULES_PATH", ".buildconnect-rag/rules.json")
        repository = RuleRepository(path)
    rules = repository.find(category, jurisdiction, authority, rule_ids)
    results = [check_rule(rule, metrics, context) for rule in rules]
    return RuleCheckReport(
        results=results,
        insufficient_evidence=not any(result.verification_status == Status.VERIFIED for result in results),
    ).model_dump(mode="json")
