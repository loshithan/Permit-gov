from datetime import date
from decimal import Decimal

import pytest

from buildconnect_rag.rules import (
    ConditionOperator,
    RuleCheckStatus,
    RuleCondition,
    RuleKind,
    RuleMetric,
    RuleOperator,
    RuleRepository,
    StructuredRule,
    check_regulatory_rules,
)
from buildconnect_rag.schemas import Category, Status


def numeric_rule(
    rule_id: str,
    operator: RuleOperator,
    threshold: str,
    verification_status: Status = Status.VERIFIED,
) -> StructuredRule:
    return StructuredRule(
        rule_id=rule_id,
        name="Synthetic test threshold (not a regulation)",
        kind=RuleKind.NUMERIC,
        category=Category.DENSITY,
        authority="Test authority",
        jurisdiction="Test jurisdiction",
        document_title="Synthetic test fixture (not a regulation)",
        source_url="https://example.invalid/test-fixture",
        section_number="TEST-1",
        page_number=1,
        version="test-only",
        verification_status=verification_status,
        verified_by="test fixture reviewer" if verification_status == Status.VERIFIED else None,
        verified_on=date(2026, 1, 1) if verification_status == Status.VERIFIED else None,
        metric=RuleMetric.BUILDING_HEIGHT_M,
        operator=operator,
        threshold=Decimal(threshold),
        upper_threshold=Decimal(12) if operator == RuleOperator.RANGE else None,
        lower_inclusive=True if operator == RuleOperator.RANGE else None,
        upper_inclusive=True if operator == RuleOperator.RANGE else None,
        unit="m",
    )


def test_numeric_rules_respect_distinct_thresholds_and_opposite_operators():
    repository = RuleRepository()
    repository.add(numeric_rule("greater-than-8", RuleOperator.GT, "8"))
    repository.add(numeric_rule("less-than-or-equal-10", RuleOperator.LTE, "10"))
    repository.add(numeric_rule("greater-than-10", RuleOperator.GT, "10"))

    report = check_regulatory_rules(
        {"building_height_m": 9},
        repository=repository,
    )
    results = {item["rule_id"]: item["status"] for item in report["results"]}

    assert results == {
        "greater-than-8": "pass",
        "less-than-or-equal-10": "pass",
        "greater-than-10": "fail",
    }


@pytest.mark.parametrize(
    ("operator", "value", "expected"),
    [
        (RuleOperator.GT, 8, RuleCheckStatus.FAIL),
        (RuleOperator.GTE, 8, RuleCheckStatus.PASS),
        (RuleOperator.LT, 8, RuleCheckStatus.FAIL),
        (RuleOperator.LTE, 8, RuleCheckStatus.PASS),
        (RuleOperator.EQ, 8, RuleCheckStatus.PASS),
        (RuleOperator.RANGE, 8, RuleCheckStatus.PASS),
    ],
)
def test_exact_operator_boundaries(operator, value, expected):
    rule = numeric_rule("boundary", operator, "8")
    result = check_regulatory_rules(
        {"building_height_m": value},
        repository=RuleRepositoryWith(rule),
    )["results"][0]

    assert result["status"] == expected.value


def test_range_bounds_and_supported_building_metrics():
    rule = numeric_rule("height-range", RuleOperator.RANGE, "8")
    repository = RuleRepositoryWith(rule)
    assert check_regulatory_rules(
        {"building_height_m": 12}, repository=repository
    )["results"][0]["status"] == "pass"
    assert check_regulatory_rules(
        {"building_height_m": 12.1}, repository=repository
    )["results"][0]["status"] == "fail"

    for metric in RuleMetric:
        metric_rule = StructuredRule(
            rule_id=metric.value,
            name="Synthetic supported metric (not a regulation)",
            kind=RuleKind.NUMERIC,
            category=Category.DENSITY,
            authority="Test authority",
            jurisdiction="Test jurisdiction",
            document_title="Synthetic test fixture (not a regulation)",
            source_url="https://example.invalid/test-fixture",
            section_number="TEST-3",
            page_number=1,
            version="test-only",
            verification_status=Status.VERIFIED,
            verified_by="test fixture reviewer",
            verified_on=date(2026, 1, 1),
            metric=metric,
            operator=RuleOperator.GTE,
            threshold=Decimal(1),
        )
        result = check_regulatory_rules(
            {metric.value: 2}, repository=RuleRepositoryWith(metric_rule)
        )["results"][0]
        assert result["status"] == "pass"


def test_range_requires_explicit_endpoint_inclusivity():
    base = numeric_rule("range", RuleOperator.RANGE, "8")
    rule_data = base.model_dump()
    rule_data.update(lower_inclusive=False, upper_inclusive=False)
    rule = StructuredRule(**rule_data)
    repository = RuleRepositoryWith(rule)

    assert check_regulatory_rules(
        {"building_height_m": 8}, repository=repository
    )["results"][0]["status"] == "fail"
    assert check_regulatory_rules(
        {"building_height_m": 9}, repository=repository
    )["results"][0]["status"] == "pass"
    assert check_regulatory_rules(
        {"building_height_m": 12}, repository=repository
    )["results"][0]["status"] == "fail"


def test_missing_invalid_and_unverified_values_are_not_confirmed():
    repository = RuleRepository()
    repository.add(numeric_rule("verified", RuleOperator.LTE, "9"))
    repository.add(numeric_rule("unverified", RuleOperator.LTE, "12", Status.UNVERIFIED))

    missing = check_regulatory_rules({}, repository=repository)
    invalid = check_regulatory_rules({"building_height_m": "not-a-number"}, repository=repository)
    supplied = check_regulatory_rules({"building_height_m": 10}, repository=repository)

    assert [item["status"] for item in missing["results"]] == ["missing", "unverified"]
    assert invalid["results"][0]["status"] == "invalid_input"
    unverified = next(item for item in supplied["results"] if item["rule_id"] == "unverified")
    assert unverified["status"] == "unverified"
    assert unverified["required_value"] is None


def test_conditional_clearance_requires_complete_context():
    rule = StructuredRule(
        rule_id="conditional-clearance",
        name="Synthetic conditional clearance (not a regulation)",
        kind=RuleKind.CLEARANCE,
        category=Category.FIRE_TRAFFIC,
        authority="Test authority",
        jurisdiction="Test jurisdiction",
        document_title="Synthetic test fixture (not a regulation)",
        source_url="https://example.invalid/test-fixture",
        section_number="TEST-2",
        page_number=2,
        version="test-only",
        verification_status=Status.VERIFIED,
        verified_by="test fixture reviewer",
        verified_on=date(2026, 1, 1),
        condition=RuleCondition(
            operator=ConditionOperator.EQ,
            field="near_airport",
            expected=True,
        ),
        requirement="Synthetic fixture clearance",
    )

    assert check_regulatory_rules(
        {}, repository=RuleRepositoryWith(rule)
    )["results"][0]["status"] == "missing"
    assert check_regulatory_rules(
        {}, context={"near_airport": True}, repository=RuleRepositoryWith(rule)
    )["results"][0]["status"] == "required"
    assert check_regulatory_rules(
        {}, context={"near_airport": False}, repository=RuleRepositoryWith(rule)
    )["results"][0]["status"] == "not_required"


def test_repository_persists_filters_and_omits_superseded(tmp_path):
    path = tmp_path / "rules.json"
    repository = RuleRepository(path)
    repository.add(numeric_rule("current", RuleOperator.GTE, "4"))
    repository.add(numeric_rule("old", RuleOperator.GTE, "2", Status.SUPERSEDED))

    loaded = RuleRepository(path)
    selected = loaded.find(category=Category.DENSITY, authority="Test authority")

    assert [rule.rule_id for rule in selected] == ["current"]
    assert loaded.find(jurisdiction="Other") == []


def test_unverified_only_repository_reports_insufficient_evidence():
    repository = RuleRepository()
    repository.add(numeric_rule("unverified", RuleOperator.GTE, "4", Status.UNVERIFIED))

    report = check_regulatory_rules({"building_height_m": 5}, repository=repository)

    assert report["insufficient_evidence"] is True
    assert report["results"][0]["required_value"] is None


class RuleRepositoryWith(RuleRepository):
    def __init__(self, *rules):
        super().__init__()
        for rule in rules:
            self.add(rule)
