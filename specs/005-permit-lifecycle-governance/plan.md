# Implementation Plan: Permit Lifecycle Exceptions, PDPA Governance & Multi-Authority Onboarding

**Branch**: `005-permit-lifecycle-governance` | **Date**: 2026-12-08 | **Spec**: [spec.md](file:///D:/Permit-gov/specs/005-permit-lifecycle-governance/spec.md)
**Shared Foundation**: [001-sl-house-permit-system/plan.md](file:///D:/Permit-gov/specs/001-sl-house-permit-system/plan.md) & [constitution.md](file:///D:/Permit-gov/.specify/memory/constitution.md)

---

## Summary

Implement side-state lifecycle endpoints (`INFO_REQUESTED`, `PERMIT_EXPIRED`, `RENEWAL_REQUESTED`, `APPEAL`), timer-driven permit expiry & PDPA anonymization jobs, applicant lifecycle views, external clearance agency fallback portal, and multi-authority `RuleSet` verification in `permit-system/`.

## Technical Context & Shared Contracts

- **Depends On**: `001-sl-house-permit-system` Phases 1–3 (Orchestrator state machine, ARQ scheduler, `RuleSet` engine, immutable audit triggers, trilingual portal).
- **Contracts**: `/cases/{caseId}/renewal-request`, `/cases/{caseId}/appeal`, `/cases/{caseId}/info-response`, and external clearance response endpoints aligned with [orchestrator-pools.openapi.yaml](file:///D:/Permit-gov/specs/001-sl-house-permit-system/contracts/orchestrator-pools.openapi.yaml).

## Source Paths (`permit-system/`)

```text
permit-system/
├── backend/
│   ├── src/orchestrator/
│   │   ├── routes_lifecycle.py                         # INFO_REQUESTED, /renewal-request, /appeal routes
│   │   └── scheduler.py                                # Permit expiry timer & PDPA retention anonymizer job
│   └── tests/scenarios/
│       ├── test_us5_lifecycle.py                       # Lifecycle & PDPA retention tests
│       └── test_multi_authority_config.py              # Second Local Authority zero-code-change test
└── frontend/
    └── src/
        ├── portal/LifecycleActions.tsx                 # Applicant INFO_REQUESTED, Renewal & Appeal UI
        └── workbenches/ClearancePortal.tsx             # External Clearance Agency fallback portal
```
