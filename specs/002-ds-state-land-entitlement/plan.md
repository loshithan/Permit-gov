# Implementation Plan: State Land Entitlement Verification via Divisional Secretariat

**Branch**: `002-ds-state-land-entitlement` | **Date**: 2026-12-08 | **Spec**: [spec.md](file:///D:/Permit-gov/specs/002-ds-state-land-entitlement/spec.md)
**Shared Foundation**: [001-sl-house-permit-system/plan.md](file:///D:/Permit-gov/specs/001-sl-house-permit-system/plan.md) & [constitution.md](file:///D:/Permit-gov/.specify/memory/constitution.md)

---

## Summary

Implement Pool 2 (Divisional Secretariat) and conditional State land routing (`State permit` / `State grant`) in `permit-system/`. The Central Orchestrator intercepts `SUBMITTED` cases with State land tenure into `ENTITLEMENT_CHECK`, dispatches RBAC-scoped `scoped_case_slice` jobs to `queue.ds`, runs `ds_supervisor` (`entitlement_agent` + `conditions_agent`) via `google-adk` (`GOOGLE_GENAI_USE_VERTEXAI=FALSE`), and enforces a mandatory DS Land Officer `HumanDecision` before advancing to Local Authority `REGISTERED`.

## Technical Context & Shared Contracts

- **Depends On**: `001-sl-house-permit-system` Phases 1–2 (PostgreSQL schema, Orchestrator state machine, RBAC middleware, `WorkspacePort`, non-Vertex LLM provider, base supervisor runner).
- **Queue**: `queue.ds` (`VERIFY_STATE_ENTITLEMENT`) conforming to [inter-pool-events.schema.json](file:///D:/Permit-gov/specs/001-sl-house-permit-system/contracts/inter-pool-events.schema.json).
- **API**: `/cases/{caseId}/handover` & `/cases/{caseId}/decisions` (`CONFIRM_ENTITLEMENT` | `REFUSE_ENTITLEMENT` | `REQUEST_INFO`) per [orchestrator-pools.openapi.yaml](file:///D:/Permit-gov/specs/001-sl-house-permit-system/contracts/orchestrator-pools.openapi.yaml).

## Pool 2 Agent Design (`permit-system/backend/src/pools/divisional_secretariat/`)

1. **`ds_supervisor`**: Coordinates `entitlement_agent` and `conditions_agent`; always sets `handover_required = true` (`STATUTORY_DECISION_REQUIRED`).
2. **`entitlement_agent`**: Verifies LDO permit/grant validity, holder identity (and succession endorsements), survey plan lot alignment, and DS ledger/register arrears (including manual register upload fallback).
3. **`conditions_agent`**: Extracts special LDO covenants/conditions (residential-only, non-alienation, reservations) and evaluates conflicts against proposed `Drawing.declared_metrics` and `LandParcel.extent_perches`.

## State Transitions

- `SUBMITTED` -> `ENTITLEMENT_CHECK` (guard: `LandParcel.type IN ('State permit', 'State grant')`; enqueues `VERIFY_STATE_ENTITLEMENT` to `queue.ds`).
- `ENTITLEMENT_CHECK` -> `ENTITLEMENT_CONFIRMED` (guard: DS Land Officer `HumanDecision = CONFIRM_ENTITLEMENT`) -> `REGISTERED` (enqueues `REGISTER_AND_EVALUATE_PERMIT` to `queue.la_permit`).
- `ENTITLEMENT_CHECK` -> `REJECTED` (guard: DS Land Officer `HumanDecision = REFUSE_ENTITLEMENT` + rationale).

## Source Paths (`permit-system/`)

```text
permit-system/
├── backend/
│   ├── src/
│   │   ├── orchestrator/state_machine.py               # Conditional DS routing & DS scoped_case_slice
│   │   └── pools/divisional_secretariat/
│   │       ├── agents.py                               # ds_supervisor, entitlement_agent, conditions_agent
│   │       └── worker.py                               # ARQ worker consuming queue.ds
│   └── tests/scenarios/test_us2_state_land.py          # TC-02 E2E scenario test
└── frontend/
    └── src/workbenches/DsLandOfficerWorkbench.tsx      # DS Land Officer handover & sign-off UI
```
