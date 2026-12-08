# Feature Specification: State Land Entitlement Verification via Divisional Secretariat

**Feature Branch**: `002-ds-state-land-entitlement`
**Parent Platform Spec**: [001-sl-house-permit-system](../001-sl-house-permit-system/spec.md)
**Created**: 2026-12-08
**Status**: Clarified & Ready for Planning

**Input**: Pool 2 (Divisional Secretariat) capability for verifying Land Development Ordinance (LDO) permits and grants before Local Authority development permit registration, built on Google ADK (`google-adk`, `GOOGLE_GENAI_USE_VERTEXAI=FALSE`) and Google Workspace.

---

## User Scenarios & Testing *(mandatory)*

### User Story - State Land Entitlement Verification via Divisional Secretariat (Priority: P2)

An applicant building on State land held under a Land Development Ordinance (LDO) permit or grant submits a house construction application without an ordinary private deed. Before the Local Authority processes planning regulations, the Central Orchestrator routes the case to the Divisional Secretariat pool to verify permit/grant status, holder identity, survey reference, land-use conditions, and outstanding arrears. A Divisional Secretariat Land Officer must explicitly confirm or refuse entitlement before the case can proceed to Local Authority registration.

**Why this priority**: State permit/grant land requires statutory pre-clearance by a separate institution (Divisional Secretariat) with strict cross-institution data isolation and mandatory Land Officer sign-off.

**Independent Test**: Run `test_state_grant_entitlement_gate` (TC-02) by submitting a `State grant` or `State permit` case and verifying that it enters `ENTITLEMENT_CHECK`, blocks `REGISTERED` until the DS Land Officer records `CONFIRM_ENTITLEMENT`, isolates DS views from unrelated LA deliberations, and routes back or rejects (`REFUSE_ENTITLEMENT` / `INFO_REQUESTED`) when conditions or arrears fail.

**Acceptance Scenarios**:

1. **Given** an application with `LandParcel.type = "State grant"` or `"State permit"`, **When** the case is `SUBMITTED`, **Then** the Orchestrator routes to `ENTITLEMENT_CHECK` in the Divisional Secretariat pool (`queue.ds`) rather than directly to `REGISTERED`.
2. **Given** the `entitlement_agent` and `conditions_agent` complete checks with cited LDO conditions and arrears status, **When** the DS Land Officer reviews the handover and records `CONFIRM_ENTITLEMENT`, **Then** the case transitions to `ENTITLEMENT_CONFIRMED` and proceeds to Local Authority `REGISTERED`.
3. **Given** the `conditions_agent` detects a conflict with permit/grant conditions or `entitlement_agent` detects unpaid arrears (or confidence is below threshold), **When** handed over to the DS Land Officer, **Then** the officer can reject (`REFUSE_ENTITLEMENT`), request clarification (`INFO_REQUESTED`), or record a reasoned override (`rationale >= 10` chars).
4. **Given** a DS Land Officer accesses the system, **When** querying cases or Drive artifacts, **Then** cross-institution RBAC restricts visibility to `DS` / `SHARED` `visibility_scope` only and blocks unrelated Local Authority or UDA internal records (`403 Forbidden`).

### Edge Cases

- **Handwritten endorsements or vernacular legal phrasing**: Older LDO permits/grants with handwritten succession endorsements reduce `conditions_agent` confidence below `RuleSet.confidence_thresholds` and force mandatory DS Land Officer verification.
- **Identity or survey lot mismatch**: Discrepancies between `LDO_PERMIT`/`LDO_GRANT` holder NIC, `APPLICANT_ID`, and `SURVEY_PLAN` lot/extent halt progression and surface mismatch evidence in the handover package.
- **No electronic DS ledger API**: When a Divisional Secretariat lacks a digital land ledger API, `query_ds_ledger` falls back to officer-uploaded DS register extracts without stalling the workflow.

---

## Requirements *(mandatory)*

### Functional Requirements

- **FR-DS-001 (Conditional State Land Routing)**: The Orchestrator MUST route cases through `SUBMITTED -> ENTITLEMENT_CHECK -> ENTITLEMENT_CONFIRMED -> REGISTERED` if and only if `LandParcel.type` is `State permit` or `State grant`, bypassing those states for `private` land.
- **FR-DS-002 (Pool 2 Isolation & Supervisor/Specialists)**: Pool 2 (`ds_supervisor`, `entitlement_agent`, `conditions_agent`) MUST consume RBAC-filtered `scoped_case_slice` jobs from `queue.ds` with zero direct DB coupling to Pool 3 (LA Permit) or Pool 4 (UDA).
- **FR-DS-003 (Mandatory DS Land Officer Gate)**: `ds_supervisor` MUST ALWAYS set `handover_required = true` (`STATUTORY_DECISION_REQUIRED`). No AI agent may confirm or refuse State land entitlement.
- **FR-DS-004 (Reasoned Override Enforcement)**: Departing from agent recommendations (e.g., confirming entitlement despite flagged arrears or condition ambiguity) MUST require a written rationale (`>= 10` characters) persisted in `HumanDecision`.
- **FR-DS-005 (Cross-Institution Visibility Isolation)**: DS officers MUST NOT view unrelated LA internal deliberations or UDA committee papers; once `ENTITLEMENT_CONFIRMED`, DS scope retains only statutory entitlement history.
- **FR-DS-006 (Trilingual Notices & Manual Register Fallback)**: All applicant-facing DS info requests and refusal notices MUST support `si`, `ta`, and `en`, and support manual DS register extract uploads.

### Key Entities (Shared in `001-sl-house-permit-system/data-model.md`)

- **LandParcel**: `type` (`State permit` | `State grant`), LDO instrument reference, survey plan reference, extent.
- **Document**: `LDO_PERMIT`, `LDO_GRANT`, `SURVEY_PLAN`, `APPLICANT_ID`, and DS register extracts with `visibility_scope`.
- **AgentAction & HumanDecision**: Immutable audit records for `entitlement_agent`, `conditions_agent`, `ds_supervisor`, and DS Land Officer decisions.

## Success Criteria

- **SC-DS-001**: 100% of `State permit` and `State grant` applications block `REGISTERED` until an authenticated DS Land Officer records `CONFIRM_ENTITLEMENT`.
- **SC-DS-002**: 100% of cross-institution access attempts by DS roles against LA/UDA-only resources return `403` and are audit-logged.
- **SC-DS-003**: `test_state_grant_entitlement_gate` (TC-02) passes end-to-end across confirmation, arrears/condition refusal, and reasoned override paths.
