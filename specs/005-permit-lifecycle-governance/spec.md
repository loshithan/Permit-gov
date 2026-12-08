# Feature Specification: Permit Lifecycle Exceptions, PDPA Governance & Multi-Authority Onboarding

**Feature Branch**: `005-permit-lifecycle-governance`
**Parent Platform Spec**: [001-sl-house-permit-system](../001-sl-house-permit-system/spec.md)
**Created**: 2026-12-08
**Status**: Clarified & Ready for Planning

**Input**: Side-state lifecycle workflows (`INFO_REQUESTED`, `PERMIT_EXPIRED`, `RENEWAL_REQUESTED`, `APPEAL`), external clearance agency manual fallback portal, PDPA No. 9 of 2022 data retention/anonymization sweeps, and multi-authority `RuleSet` onboarding verification.

---

## User Scenarios & Testing *(mandatory)*

### User Story - Permit Expiry, Renewal, Info Requests, Appeals & Governance (Priority: P5)

Throughout any stage of a permit or CoC application, the system handles statutory lifecycle exceptions and cross-cutting governance: pausing for applicant clarification (`INFO_REQUESTED`) and resuming cleanly from the prior stage; tracking timer-driven permit expiry (`PERMIT_EXPIRED`) and extensions (`RENEWAL_REQUESTED` when construction has started within `RuleSet` extension limits); routing applicant appeals (`APPEAL`) to human officer/committee review; providing a manual dispatch/upload portal for external clearance agencies lacking APIs; executing PDPA retention/anonymization sweeps; and onboarding additional Local Authorities purely through `RuleSet` configuration.

**Why this priority**: Guarantees zero stalled cases across multi-year construction timelines, legal completeness under Sri Lankan PDPA & administrative law, and zero-code-change scalability across Local Authorities.

**Independent Test**: Run `test_us5_lifecycle.py` and `test_multi_authority_config.py` covering `INFO_REQUESTED` round-trip, timer-driven `PERMIT_EXPIRED` -> `RENEWAL_REQUESTED` (with work-started proof validation), `APPEAL` handover, PDPA anonymization sweep, and onboarding a second Local Authority `RuleSet` with zero code changes.

**Acceptance Scenarios**:

1. **Given** an officer or completeness check flags missing information (`INFO_REQUESTED`), **When** the applicant submits updated documents/clarifications in `si`, `ta`, or `en`, **Then** the Orchestrator resumes the case from the recorded `previous_state` with full audit lineage.
2. **Given** an issued permit approaches or passes its configured validity deadline (`RuleSet.sla_timelines_days.permit_validity_days`), **When** the scheduler timer triggers, **Then** the applicant receives trilingual reminders and eligible cases (with work-started proof up to configured cap) may transition to `RENEWAL_REQUESTED` -> human decision, or `PERMIT_EXPIRED`.
3. **Given** an applicant files an `APPEAL` against a refusal or deviation finding, **When** submitted within the configured appeal window, **Then** the Orchestrator creates a human handover package with full cited audit history (never resolved autonomously by AI).
4. **Given** a second Local Authority is onboarded with distinct fees, setbacks, clearance triggers, and thresholds in a new `RuleSet` version, **When** applications are submitted for that authority, **Then** all calculations and checks execute with zero application code changes.

### Edge Cases

- **Renewal past extension cap or without work-started proof**: Denied or flagged for human officer review per `RuleSet` extension cap rules (e.g., 1-year base validity extendable up to 2 years pending institutional confirmation).
- **PDPA anonymization vs. immutable audit log**: Personal identifiers (NIC, phone, email) are redacted/anonymized after configured retention deadlines while preserving immutable statutory decision history and non-PII rule citations.

---

## Requirements *(mandatory)*

### Functional Requirements

- **FR-LC-001 (`INFO_REQUESTED` Resume)**: Any pre-decision stage MUST support entering `INFO_REQUESTED` with `previous_state` tracking and resuming deterministically upon applicant submission.
- **FR-LC-002 (Permit Validity, Expiry & Renewal)**: The scheduler MUST monitor `Permit.valid_until`, send trilingual expiry notices, transition overdue permits to `PERMIT_EXPIRED`, and validate `RENEWAL_REQUESTED` (requiring work-started evidence and human approval).
- **FR-LC-003 (Appeals Handover)**: Refused or disputed cases MUST support `APPEAL` filing and mandatory human officer/committee review.
- **FR-LC-004 (External Clearance Portal Fallback)**: Non-API external clearance agencies MUST be able to view scoped site/plan extracts and upload signed clearance responses via an external fallback portal or Gmail packet workflow.
- **FR-LC-005 (PDPA Retention Sweeps)**: Scheduled retention jobs MUST enforce configurable per-authority anonymization/archival policies without breaking immutable audit trails.
- **FR-LC-006 (Multi-Authority Zero-Code Onboarding)**: Onboarding new Municipal Councils, Urban Councils, or Pradeshiya Sabhas MUST require only adding/publishing a `RuleSet` configuration.

### Success Criteria

- **SC-LC-001**: `test_us5_lifecycle.py` passes all `INFO_REQUESTED`, expiry/renewal, appeal, and PDPA retention tests.
- **SC-LC-002**: `test_multi_authority_config.py` verifies a second Local Authority operates end-to-end using only `RuleSet` configuration with zero code changes (`SC-003` from parent spec).
