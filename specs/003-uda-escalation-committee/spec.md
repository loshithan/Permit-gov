# Feature Specification: UDA Escalation & Committee Decision Flow

**Feature Branch**: `003-uda-escalation-committee`
**Parent Platform Spec**: [001-sl-house-permit-system](../001-sl-house-permit-system/spec.md)
**Created**: 2026-12-08
**Status**: Clarified & Ready for Planning

**Input**: Pool 4 (UDA Escalation) capability for large-development direct Enforcement Division routing, regulatory variance/policy escalations from Local Authorities, cited Google Docs committee paper drafting, and UDA Director Enforcement / Committee human decision return to Local Authority.

---

## User Scenarios & Testing *(mandatory)*

### User Story - UDA Escalation & Committee Decision Flow (Priority: P3)

A Local Authority application triggers an escalation condition—such as regulatory non-compliance/variance request, policy ambiguity, missing `RuleSet` clause (`OUTSIDE_CONFIGURATION`), or a configured large-development threshold requiring direct UDA Enforcement Division routing. The Orchestrator routes the case to `ESCALATED_TO_UDA`, where the UDA Escalation pool classifies the issue, retrieves relevant UDA regulations and anonymized precedents with citations, and drafts a Google Docs committee paper for the UDA Director Enforcement or designated committee (`Regional Committee`, `UDA Sub Committee`, or `Main Committee`). Once the UDA human gate records `UDA_DECISION`, the Orchestrator returns the decision and conditions to the Local Authority pool for final permit issuance or refusal.

**Why this priority**: Preserves statutory UDA oversight for exceptions, large developments, and policy conflicts without stalling delegated Local Authority approvals.

**Independent Test**: Run `test_uda_escalation_and_return` (TC-03) by triggering both a setback-variance escalation and a direct large-development Enforcement trigger, verifying UDA tier triage, cited committee paper generation, UDA human decision recording, and return routing to the Local Authority pool with condition propagation.

**Acceptance Scenarios**:

1. **Given** an application exceeding configured Local Authority delegation thresholds (`direct_uda_enforcement = true`) or flagged for escalation at `DECISION_PENDING`, **When** routed to `ESCALATED_TO_UDA`, **Then** `triage_agent` routes it to the configured UDA tier and `interpretation_agent` + `committee_paper_agent` prepare a cited Google Docs dossier.
2. **Given** the UDA Director Enforcement or Committee reviews the handover package, **When** they record `UDA_DECISION` (`APPROVED` with conditions/variance or `REJECTED`) with statutory reasons, **Then** the Orchestrator returns the decision to the Local Authority pool for final permit issuance or rejection notification.
3. **Given** `triage_agent` detects ambiguity between UDA committee tiers or `interpretation_agent` finds conflicting circulars, **When** building the handover, **Then** the ambiguity is flagged explicitly for Director Enforcement routing confirmation.

### Edge Cases

- **Missing or conflicting circulars**: When UDA circulars conflict or no direct precedent exists, `interpretation_agent` lowers confidence below threshold and flags `RULE_CONFLICT_OR_MISSING` rather than fabricating citations.
- **Direct Enforcement vs. LA escalation**: Large developments routed directly after `REGISTERED` (`fee_paid = true` and `direct_uda_enforcement = true`) skip LA inspection until UDA Enforcement rules or returns instructions.

---

## Requirements *(mandatory)*

### Functional Requirements

- **FR-UDA-001 (Dual Escalation Entry Paths)**: The Orchestrator MUST support both direct post-registration UDA Enforcement routing (`REGISTERED -> ESCALATED_TO_UDA`) and officer/rule escalation (`DECISION_PENDING -> ESCALATED_TO_UDA`), plus return via `UDA_DECISION`.
- **FR-UDA-002 (Pool 4 Triage, Interpretation & Committee Paper)**: Pool 4 (`uda_supervisor`, `triage_agent`, `interpretation_agent`, `committee_paper_agent`) MUST classify the UDA tier strictly from `RuleSet.uda_escalation_thresholds`, retrieve verified regulations/precedents with citations, and produce a Google Docs `DRAFT` committee paper.
- **FR-UDA-003 (Mandatory UDA Human Gate)**: `uda_supervisor` MUST ALWAYS hand over (`STATUTORY_DECISION_REQUIRED`) to the UDA Director Enforcement or Committee; no AI agent may approve or reject an escalation.
- **FR-UDA-004 (Condition Propagation to LA)**: Conditions attached to an approved `UDA_DECISION` MUST propagate into the governing Local Authority `Permit` draft and compliance checklist.

### Success Criteria

- **SC-UDA-001**: 100% of UDA committee papers cite verified regulation sections, LA findings, and inspection observations, and remain marked `DRAFT` until human decision.
- **SC-UDA-002**: `test_uda_escalation_and_return` (TC-03) passes end-to-end across direct Enforcement routing, committee return, and condition propagation.
