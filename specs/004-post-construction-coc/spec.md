# Feature Specification: Post-Construction Certificate of Conformity (CoC) & Deviation Handling

**Feature Branch**: `004-post-construction-coc`
**Parent Platform Spec**: [001-sl-house-permit-system](../001-sl-house-permit-system/spec.md)
**Created**: 2026-12-08
**Status**: Clarified & Ready for Planning

**Input**: Pool 5 (Conformity) capability for post-construction Certificate of Conformity (CoC) applications, multimodal as-built vs. approved-plan comparison, CoC Inspector site verification, deviation notice generation (`si`/`ta`/`en`), remediation resubmission, and signed CoC issuance.

---

## User Scenarios & Testing *(mandatory)*

### User Story - Post-Construction Certificate of Conformity (CoC) & Deviation Handling (Priority: P4)

After constructing the house under an issued development permit, the applicant requests a Certificate of Conformity (CoC) from the governing Local Authority with as-built drawings, completion declarations, and georeferenced construction photos. The Orchestrator transitions the case to `COC_REQUESTED` and dispatches to Pool 5 (Conformity), where `as_built_comparison_agent` compares submitted evidence against the approved permit drawings, `RuleSet.coc_tolerances`, and permit/clearance/UDA conditions. A human CoC Inspector performs on-site verification (`COC_INSPECTION`), and `certificate_draft_agent` drafts either the Certificate of Conformity (`COC_ISSUED`) or a trilingual List of Deviations Notice (`DEVIATIONS_FOUND`) for remediation and resubmission.

**Why this priority**: Completes the statutory building lifecycle while keeping construction-phase and occupancy verification cleanly decoupled from Phase 1 intake and permit issuance.

**Independent Test**: Run `test_coc_with_deviations_and_remediation` (TC-05) starting from a case in `PERMIT_ISSUED` / `CONSTRUCTION`, submitting non-matching as-built evidence first (verifying variance detection, `DEVIATIONS_FOUND`, and trilingual deviation notice), then submitting remediated evidence and recording CoC Inspector sign-off (`COC_ISSUED`).

**Acceptance Scenarios**:

1. **Given** a case in `CONSTRUCTION` (or `PERMIT_ISSUED`), **When** the applicant submits a CoC request with as-built evidence, **Then** the case transitions to `COC_REQUESTED` and `as_built_comparison_agent` flags dimensional, setback, or condition variances with citations.
2. **Given** the CoC Inspector completes `COC_INSPECTION`, **When** the constructed house matches approved plans within `RuleSet.coc_tolerances`, **Then** the inspector signs and triggers `COC_ISSUED` with a SHA-256 locked PDF certificate.
3. **Given** material deviations exist on site, **When** the CoC Inspector records findings, **Then** the case enters `DEVIATIONS_FOUND` with a trilingual (`si`/`ta`/`en`) List of Deviations Notice, allowing remediation resubmission back to `COC_REQUESTED`.

### Edge Cases

- **Concealed works or missing elevation photos**: Unverified drainage/septic setbacks or missing angles lower `as_built_comparison_agent` confidence below threshold and force explicit CoC Inspector on-site verification items.
- **Permit expired before CoC request**: CoC submission against an expired permit checks `RuleSet` grace/renewal rules and routes to renewal/regularization handling rather than silently issuing a CoC.

---

## Requirements *(mandatory)*

### Functional Requirements

- **FR-COC-001 (CoC Lifecycle State Transitions)**: The Orchestrator MUST enforce `PERMIT_ISSUED -> CONSTRUCTION -> COC_REQUESTED -> COC_INSPECTION -> (COC_ISSUED | DEVIATIONS_FOUND)` and remediation loop `DEVIATIONS_FOUND -> COC_REQUESTED`.
- **FR-COC-002 (As-Built vs. Approved Comparison)**: `as_built_comparison_agent` MUST compare as-built drawings/photos against approved `Drawing` artifacts, `Permit.conditions`, and `RuleSet.coc_tolerances` with exact citations.
- **FR-COC-003 (Mandatory CoC Inspector Gate)**: `conformity_supervisor` MUST ALWAYS require physical `COC_INSPECTION` and human CoC Inspector sign-off (`STATUTORY_DECISION_REQUIRED`); no AI agent may issue or refuse a CoC.
- **FR-COC-004 (Trilingual CoC & Deviation Notices)**: `certificate_draft_agent` MUST produce `DRAFT` Google Docs outputs in `si`/`ta`/`en` and lock signed CoC PDFs with SHA-256 checksums upon `COC_ISSUED`.

### Success Criteria

- **SC-COC-001**: 100% of CoC issuances and deviation refusals trace to an authenticated human CoC Inspector `HumanDecision` and `Inspection` record.
- **SC-COC-002**: `test_coc_with_deviations_and_remediation` (TC-05) passes end-to-end across deviation detection, trilingual notice output, remediation resubmission, and CoC issuance.
