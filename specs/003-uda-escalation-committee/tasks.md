---
description: "Actionable task list for Feature 003: UDA Escalation & Committee Decision Flow"
---

# Tasks: UDA Escalation & Committee Decision Flow

**Input**: [spec.md](file:///D:/Permit-gov/specs/003-uda-escalation-committee/spec.md), [plan.md](file:///D:/Permit-gov/specs/003-uda-escalation-committee/plan.md)
**Prerequisites**: `001-sl-house-permit-system` Phases 1–2 (and `US1` LA Permit flow) complete.

---

## Phase 1: Verification Tests

- [ ] T035 [P] [US3] Write E2E scenario test for TC-03 (`test_uda_escalation_and_return`: UDA escalation + direct Enforcement routing + committee paper draft + UDA decision return to LA) in `permit-system/backend/tests/scenarios/test_us3_uda_escalation.py`

## Phase 2: Pool 4, Orchestrator Escalation & Workbench

- [ ] T036 [P] [US3] Implement Pool 4 UDA agents (`triage_agent`, `interpretation_agent`, `committee_paper_agent`) and `uda_supervisor` in `permit-system/backend/src/pools/uda_escalation/agents.py`
- [ ] T037 [P] [US3] Implement Pool 4 ARQ worker consuming `queue.uda` in `permit-system/backend/src/pools/uda_escalation/worker.py`
- [ ] T038 [US3] Wire `ESCALATED_TO_UDA -> UDA_DECISION -> APPROVED | REJECTED` and `direct_uda_enforcement` routing in `permit-system/backend/src/orchestrator/state_machine.py`
- [ ] T039 [P] [US3] Build UDA Director Enforcement & Committee Workbench in `permit-system/frontend/src/workbenches/UdaCommitteeWorkbench.tsx`

**Checkpoint**: UDA escalation, cited committee paper drafting, and committee decision return operational end-to-end (`TC-03` passing).
