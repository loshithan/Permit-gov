# Implementation Plan: UDA Escalation & Committee Decision Flow

**Branch**: `003-uda-escalation-committee` | **Date**: 2026-12-08 | **Spec**: [spec.md](file:///D:/Permit-gov/specs/003-uda-escalation-committee/spec.md)
**Shared Foundation**: [001-sl-house-permit-system/plan.md](file:///D:/Permit-gov/specs/001-sl-house-permit-system/plan.md) & [constitution.md](file:///D:/Permit-gov/.specify/memory/constitution.md)

---

## Summary

Implement Pool 4 (UDA Escalation) and Orchestrator escalation/return transitions in `permit-system/`. Cases escalated via `direct_uda_enforcement` or Local Authority Authorised Officer decision enter `ESCALATED_TO_UDA`, enqueue `TRIAGE_AND_DRAFT_UDA_PAPER` to `queue.uda`, execute `uda_supervisor` (`triage_agent`, `interpretation_agent`, `committee_paper_agent`) using `google-adk` and Google Docs drafts, and return `UDA_DECISION` to the Local Authority pool after human sign-off.

## Technical Context & Shared Contracts

- **Depends On**: `001-sl-house-permit-system` Phases 1–3 (`RuleSet.uda_escalation_thresholds`, `WorkspacePort` Google Docs adapter, Orchestrator handover/decision endpoints).
- **Queue**: `queue.uda` (`TRIAGE_AND_DRAFT_UDA_PAPER`) per [inter-pool-events.schema.json](file:///D:/Permit-gov/specs/001-sl-house-permit-system/contracts/inter-pool-events.schema.json).

## Pool 4 Agent Design (`permit-system/backend/src/pools/uda_escalation/`)

1. **`uda_supervisor`**: Coordinates triage, interpretation, and Google Docs committee paper drafting; always hands over (`STATUTORY_DECISION_REQUIRED`).
2. **`triage_agent`**: Classifies escalation tier (`Director Enforcement`, `Regional Committee`, `UDA Sub Committee`, `Main Committee`) strictly from `RuleSet.uda_escalation_thresholds`.
3. **`interpretation_agent`**: Searches verified UDA regulations and anonymized prior committee precedents with exact clause/precedent citations.
4. **`committee_paper_agent`**: Generates a Google Docs `DRAFT` committee paper summarizing LA findings, inspection observations, regulations, and structured decision options.

## Source Paths (`permit-system/`)

```text
permit-system/
├── backend/
│   ├── src/
│   │   ├── orchestrator/state_machine.py               # ESCALATED_TO_UDA, direct_uda_enforcement & UDA_DECISION return
│   │   └── pools/uda_escalation/
│   │       ├── agents.py                               # uda_supervisor, triage_agent, interpretation_agent, committee_paper_agent
│   │       └── worker.py                               # ARQ worker consuming queue.uda
│   └── tests/scenarios/test_us3_uda_escalation.py      # TC-03 E2E scenario test
└── frontend/
    └── src/workbenches/UdaCommitteeWorkbench.tsx       # UDA Director Enforcement & Committee Workbench
```
