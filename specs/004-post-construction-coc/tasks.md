---
description: "Actionable task list for Feature 004: Post-Construction Certificate of Conformity (CoC) & Deviation Handling"
---

# Tasks: Post-Construction Certificate of Conformity (CoC) & Deviation Handling

**Input**: [spec.md](file:///D:/Permit-gov/specs/004-post-construction-coc/spec.md), [plan.md](file:///D:/Permit-gov/specs/004-post-construction-coc/plan.md)
**Prerequisites**: `001-sl-house-permit-system` Phases 1–3 (`Permit` issuance) complete.

---

## Phase 1: Verification Tests

- [ ] T040 [P] [US4] Write E2E scenario test for TC-05 (`test_coc_with_deviations_and_remediation`: deviation detection -> `DEVIATIONS_FOUND` -> remediation resubmission -> `COC_ISSUED`) in `permit-system/backend/tests/scenarios/test_us4_coc.py`

## Phase 2: Pool 5, CoC Routes & Inspector Workbench

- [ ] T041 [P] [US4] Implement Pool 5 Conformity agents (`as_built_comparison_agent`, `certificate_draft_agent`) and `conformity_supervisor` in `permit-system/backend/src/pools/conformity/agents.py`
- [ ] T042 [P] [US4] Implement Pool 5 ARQ worker consuming `queue.coc` in `permit-system/backend/src/pools/conformity/worker.py`
- [ ] T043 [US4] Implement `/cases/{id}/coc-request`, CoC inspection findings handler, and signed CoC PDF locking in `permit-system/backend/src/orchestrator/routes_coc.py`
- [ ] T044 [P] [US4] Build CoC Inspector Verification & Sign-Off Workbench in `permit-system/frontend/src/workbenches/CocInspectorWorkbench.tsx`

**Checkpoint**: Full building lifecycle from permit issuance through CoC issuance / deviation remediation complete (`TC-05` passing).
