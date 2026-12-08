---
description: "Actionable task list for Feature 005: Permit Lifecycle Exceptions, PDPA Governance & Multi-Authority Onboarding"
---

# Tasks: Permit Lifecycle Exceptions, PDPA Governance & Multi-Authority Onboarding

**Input**: [spec.md](file:///D:/Permit-gov/specs/005-permit-lifecycle-governance/spec.md), [plan.md](file:///D:/Permit-gov/specs/005-permit-lifecycle-governance/plan.md)
**Prerequisites**: `001-sl-house-permit-system` Phases 1–3 (`US1`) complete; full validation (`T051`) runs after Features `001`–`004`.

---

## Phase 1: Verification Tests

- [ ] T045 [P] [US5] Write lifecycle tests for `INFO_REQUESTED` round-trip, `PERMIT_EXPIRED` -> `RENEWAL_REQUESTED`, `APPEAL`, and PDPA retention anonymization in `permit-system/backend/tests/scenarios/test_us5_lifecycle.py`
- [ ] T049 [P] Seed second Local Authority `RuleSet` fixture and run multi-authority zero-code-change verification test in `permit-system/backend/tests/scenarios/test_multi_authority_config.py`

## Phase 2: Lifecycle Endpoints, Scheduler & Portals

- [ ] T046 [US5] Implement `INFO_REQUESTED`, `/renewal-request`, `/appeal`, and permit expiry/extension validation endpoints in `permit-system/backend/src/orchestrator/routes_lifecycle.py`
- [ ] T047 [US5] Add permit validity expiry timer and PDPA retention anonymizer job in `permit-system/backend/src/orchestrator/scheduler.py`
- [ ] T048 [P] [US5] Add Applicant `INFO_REQUESTED` response, Renewal Request, and Appeal submission views in `permit-system/frontend/src/portal/LifecycleActions.tsx`
- [ ] T050 [P] Add Clearance Agency external portal fallback view in `permit-system/frontend/src/workbenches/ClearancePortal.tsx`

## Phase 3: Cross-Cutting Full Validation

- [ ] T051 Run full `quickstart.md` validation suite (`pytest`, `vitest`, `playwright`) across Features `001`–`005` and verify all Constitutional gates pass

**Checkpoint**: All 5 user stories, side-state exceptions, PDPA sweeps, and multi-authority configuration verified end-to-end.
