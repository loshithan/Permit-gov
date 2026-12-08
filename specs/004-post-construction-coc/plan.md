# Implementation Plan: Post-Construction Certificate of Conformity (CoC) & Deviation Handling

**Branch**: `004-post-construction-coc` | **Date**: 2026-12-08 | **Spec**: [spec.md](file:///D:/Permit-gov/specs/004-post-construction-coc/spec.md)
**Shared Foundation**: [001-sl-house-permit-system/plan.md](file:///D:/Permit-gov/specs/001-sl-house-permit-system/plan.md) & [constitution.md](file:///D:/Permit-gov/.specify/memory/constitution.md)

---

## Summary

Implement Pool 5 (Conformity) and CoC lifecycle routes/workbench in `permit-system/`. Applicants submit CoC requests against active permits via `/cases/{id}/coc-request`, Pool 5 (`conformity_supervisor`, `as_built_comparison_agent`, `certificate_draft_agent`) executes on `queue.coc`, a human CoC Inspector records on-site inspection findings, and the system either issues a SHA-256 locked CoC (`COC_ISSUED`) or a trilingual List of Deviations Notice (`DEVIATIONS_FOUND`).

## Technical Context & Shared Contracts

- **Depends On**: `001-sl-house-permit-system` Phases 1–3 (`Permit`, `Certificate`, `Inspection`, Google Docs & Drive adapters, trilingual renderer).
- **Queue**: `queue.coc` (`COMPARE_AS_BUILT_AND_DRAFT_COC`) per [inter-pool-events.schema.json](file:///D:/Permit-gov/specs/001-sl-house-permit-system/contracts/inter-pool-events.schema.json).

## Pool 5 Agent Design (`permit-system/backend/src/pools/conformity/`)

1. **`conformity_supervisor`**: Coordinates as-built comparison and draft generation; always hands over to CoC Inspector (`SITE_INSPECTION_REQUIRED` + `STATUTORY_DECISION_REQUIRED`).
2. **`as_built_comparison_agent`**: Compares approved drawings and `Permit.conditions` against `AS_BUILT` drawings/photos and `RuleSet.coc_tolerances`.
3. **`certificate_draft_agent`**: Drafts either `COC_DRAFT` or `DEVIATION_NOTICE_DRAFT` (`si`/`ta`/`en`) in Google Docs strictly from verified CoC Inspector findings.

## Source Paths (`permit-system/`)

```text
permit-system/
├── backend/
│   ├── src/
│   │   ├── orchestrator/routes_coc.py                  # /cases/{id}/coc-request, CoC inspection & signed PDF lock
│   │   └── pools/conformity/
│   │       ├── agents.py                               # conformity_supervisor, as_built_comparison_agent, certificate_draft_agent
│   │       └── worker.py                               # ARQ worker consuming queue.coc
│   └── tests/scenarios/test_us4_coc.py                 # TC-05 E2E scenario test
└── frontend/
    └── src/workbenches/CocInspectorWorkbench.tsx       # CoC Inspector verification & sign-off UI
```
