---
description: "Actionable task list for Feature 002: Divisional Secretariat State Land Entitlement Verification"
---

# Tasks: State Land Entitlement Verification via Divisional Secretariat

**Input**: [spec.md](file:///D:/Permit-gov/specs/002-ds-state-land-entitlement/spec.md), [plan.md](file:///D:/Permit-gov/specs/002-ds-state-land-entitlement/plan.md)
**Prerequisites**: `001-sl-house-permit-system` Phase 1 (Setup) and Phase 2 (Foundational) complete.

---

## Phase 1: Verification Tests

- [ ] T030 [P] [US2] Write E2E scenario test for TC-02 (`test_state_grant_entitlement_gate`: `State grant` & `State permit` routing, arrears/conditions flag, DS Land Officer confirmation & refusal, cross-institution RBAC isolation) in `permit-system/backend/tests/scenarios/test_us2_state_land.py`

## Phase 2: Pool 2, Orchestrator Routing & Workbench

- [ ] T031 [P] [US2] Implement Pool 2 DS agents (`entitlement_agent`, `conditions_agent`) and `ds_supervisor` using `google-adk` in `permit-system/backend/src/pools/divisional_secretariat/agents.py`
- [ ] T032 [P] [US2] Implement Pool 2 ARQ worker consuming `queue.ds` in `permit-system/backend/src/pools/divisional_secretariat/worker.py`
- [ ] T033 [US2] Wire conditional `SUBMITTED -> ENTITLEMENT_CHECK -> ENTITLEMENT_CONFIRMED -> REGISTERED` routing and DS-scoped `scoped_case_slice` projections in `permit-system/backend/src/orchestrator/state_machine.py`
- [ ] T034 [P] [US2] Build DS Land Officer Entitlement Verification Workbench in `permit-system/frontend/src/workbenches/DsLandOfficerWorkbench.tsx`

**Checkpoint**: `State permit` / `State grant` cases verified by Divisional Secretariat independently of private-land cases, with `test_state_grant_entitlement_gate` passing.
