# Feature Specification: Sri Lanka House Building Permit & CoC Case-Management System

**Feature Branch**: `001-sl-house-permit-system`

**Created**: 2026-12-08

**Status**: Clarified & Ready for Planning

**Input**: Multi-agent case-management system with mandatory human decision points for processing house development permit and Certificate of Conformity (CoC) applications across Local Authorities, Divisional Secretariats, and the Urban Development Authority (UDA) in Sri Lanka, built on Google ADK and Google Workspace without Vertex AI.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ordinary House Development Permit Intake & Local Authority Approval (Priority: P1)

A citizen owning private land in a declared urban development area submits a house construction application in Sinhala, Tamil, or English with signed architectural/structural drawings (certified by a Chartered Architect and Chartered Engineer) and an approved survey plan. The Intake pool provides a tailored checklist, validates document completeness, and pre-screens the drawings against configured local authority rules. Once the applicant confirms submission and professionals sign, the Orchestrator routes the case to the Local Authority Permit pool, where registration, regulation verification, external clearance tracking, inspection scheduling, and recommendation drafting prepare the file for the Technical Officer's site inspection and the Authorised Officer's statutory approval and signature.

**Why this priority**: Ordinary Local Authority development permits on private land represent the core Phase 1 MVP flow and deliver immediate operational value for a pilot Local Authority.

**Independent Test**: Can be tested end-to-end with a clean private-land application in a single configured Local Authority—verifying checklist generation, completeness checks, plan pre-check, registration fee calculation, regulation checks, simulated clearances, site inspection recording, human approval signature, and permit issuance with full audit trail.

**Acceptance Scenarios**:

1. **Given** a private land parcel in a configured Local Authority, **When** an applicant requests intake guidance in Sinhala, Tamil, or English, **Then** the Intake pool produces a localized document checklist matching the land type and Local Authority `RuleSet` without exposing internal institutional data.
2. **Given** an applicant uploads all required documents and signed drawings, **When** the Completeness and Plan Pre-Check agents verify them and the applicant confirms submission, **Then** the Orchestrator transitions the case from `DRAFT` to `SUBMITTED`, assigns a Local Authority reference, calculates the fee from configuration, and routes to `REGISTERED` -> `UNDER_REVIEW`.
3. **Given** all configured clearances are received and the Technical Officer records a passing site inspection, **When** the Decision-Draft agent compiles a recommendation with cited rules and confidence score, **Then** the Authorised Officer reviews the handover package, records an `APPROVED` `HumanDecision`, and triggers `PERMIT_ISSUED` with a configurable validity period.

---

### User Story 2 - State Land Entitlement Verification via Divisional Secretariat (Priority: P2)

An applicant building on State land held under a Land Development Ordinance (LDO) permit or grant submits an application without an ordinary private deed. Before the Local Authority processes planning regulations, the Orchestrator routes the case to the Divisional Secretariat pool to verify permit/grant status, holder identity, survey reference, land-use conditions, and outstanding arrears. A Divisional Secretariat Land Officer must explicitly confirm or refuse entitlement before the case can proceed to Local Authority registration.

**Why this priority**: State permit/grant land requires statutory pre-clearance by a separate institution (Divisional Secretariat) with strict data isolation and mandatory Land Officer sign-off.

**Independent Test**: Can be tested independently by submitting a `State grant` or `State permit` case and verifying that it enters `ENTITLEMENT_CHECK`, blocks `REGISTERED` until the Land Officer records `ENTITLEMENT_CONFIRMED`, and routes back or rejects if conditions/arrears fail.

**Acceptance Scenarios**:

1. **Given** an application with `LandParcel.type = "State grant"` or `"State permit"`, **When** the case is `SUBMITTED`, **Then** the Orchestrator routes to `ENTITLEMENT_CHECK` in the Divisional Secretariat pool rather than directly to `REGISTERED`.
2. **Given** the Entitlement and Conditions agents complete checks with cited LDO conditions and arrears status, **When** the Land Officer reviews the handover and confirms entitlement, **Then** the case transitions to `ENTITLEMENT_CONFIRMED` and proceeds to Local Authority `REGISTERED`.
3. **Given** the Conditions agent detects a conflict with permit/grant conditions or unpaid arrears (or confidence is below threshold), **When** handed over to the Land Officer, **Then** the officer can reject, request clarification (`INFO_REQUESTED`), or record a reasoned override.

---

### User Story 3 - UDA Escalation & Committee Decision Flow (Priority: P3)

A Local Authority application triggers an escalation condition (e.g., regulatory non-compliance, policy ambiguity, large development threshold, or direct Enforcement Division routing). The Authorised Officer or configured rule routes the case to `ESCALATED_TO_UDA`, where the UDA Escalation pool classifies the issue, retrieves relevant regulations and precedents with citations, and prepares a committee paper for the UDA Director Enforcement or appropriate committee (Regional Committee, UDA Sub Committee, or Main Committee). Once the UDA human gate decides, the `UDA_DECISION` returns to the Local Authority pool to issue or reject the permit.

**Why this priority**: Preserves statutory UDA oversight for exceptions, large developments, and policy conflicts without stalling delegated local approvals.

**Independent Test**: Can be tested independently by flagging a setback variance or large-development trigger in a submitted case, escalating to UDA, reviewing the generated committee paper, recording a UDA committee decision, and verifying return to the Local Authority pool.

**Acceptance Scenarios**:

1. **Given** an application exceeding configured Local Authority delegation thresholds or exhibiting a rule conflict, **When** escalated to `ESCALATED_TO_UDA`, **Then** the UDA Triage agent routes it to the configured UDA level and the Interpretation + Committee Paper agents prepare a cited dossier.
2. **Given** the UDA Director Enforcement or Committee reviews the handover package, **When** they record `UDA_DECISION` (`APPROVED` or `REJECTED`) with statutory reasons, **Then** the Orchestrator returns the decision to the Local Authority pool for final permit issuance or rejection notification.

---

### User Story 4 - Post-Construction Certificate of Conformity (CoC) & Deviation Handling (Priority: P4)

After constructing the house under an issued development permit, the applicant requests a Certificate of Conformity (CoC) from the same Local Authority. The Conformity pool compares submitted as-built evidence against the approved plans and permit conditions, prepares a CoC draft or deviation list, and hands over to a human CoC Inspector for on-site verification and final signature (`COC_ISSUED`) or refusal (`DEVIATIONS_FOUND`).

**Why this priority**: Completes the statutory building lifecycle while keeping construction-phase and occupancy verification cleanly decoupled from Phase 1 intake/permit issuance.

**Independent Test**: Can be tested independently starting from a case in `PERMIT_ISSUED` / `CONSTRUCTION`, submitting as-built evidence (both matching and non-matching variants), running as-built comparison, and recording the CoC Inspector's on-site decision.

**Acceptance Scenarios**:

1. **Given** a case in `CONSTRUCTION`, **When** the applicant submits a CoC request with as-built evidence, **Then** the case transitions to `COC_REQUESTED` and the As-Built Comparison agent flags any dimensional, setback, or condition variances with citations.
2. **Given** the CoC Inspector completes `COC_INSPECTION`, **When** the building matches approved plans, **Then** the inspector signs and triggers `COC_ISSUED`; if material deviations exist, the inspector records `DEVIATIONS_FOUND` with a documented list of deviations.

---

### User Story 5 - Permit Expiry, Renewal, Info Requests, Appeals & Manual Institutional Fallbacks (Priority: P5)

Throughout any stage, the system handles real-world lifecycle exceptions: requesting additional information from the applicant (`INFO_REQUESTED`), tracking permit expiry (`PERMIT_EXPIRED`) and extensions (`RENEWAL_REQUESTED`, when construction has started within configured rules), processing applicant appeals (`APPEAL`), and falling back to manual dispatch/recording whenever an external clearance agency has no electronic API.

**Why this priority**: Ensures operational resilience, zero stalled cases, and legal completeness across multi-month/multi-year construction timelines.

**Independent Test**: Can be tested via timer-driven expiry simulation, renewal request validation, `INFO_REQUESTED` round-trip, appeal handover, and manual clearance dispatch/upload.

**Acceptance Scenarios**:

1. **Given** an issued permit approaches or passes its configured validity deadline without completion, **When** the Orchestrator timer triggers, **Then** the applicant is notified and eligible cases may enter `RENEWAL_REQUESTED` or transition to `PERMIT_EXPIRED`.
2. **Given** a required clearance agency has no API integration, **When** the Clearance agent requests clearance, **Then** it generates a dispatch packet via manual fallback channel, tracks SLA chase reminders, and allows an authorised officer to upload the scanned response to resume the workflow.

---

### Edge Cases

- **Low-confidence or unreadable documents**: Blurry scans, rotated survey plans, or handwritten LDO permits lower agent confidence below the configured threshold and MUST trigger mandatory human review (`INFO_REQUESTED` or officer verification) rather than silent approval.
- **Suspected tampering or identity mismatch**: Discrepancies between applicant ID, deed/LDO permit holder name, survey plan lot number, or professional registration numbers MUST halt automated progression and escalate immediately to a human officer with mismatch evidence.
- **Missing or conflicting `RuleSet` rules**: When a Local Authority's `RuleSet` lacks a clause for a site condition (e.g., irregular lot, steep slope, or coastal/wetland zone) or rules conflict, the agent MUST flag `OUTSIDE_CONFIGURATION` and hand over to a human officer / UDA interpretation.
- **Agent or service failure mid-workflow**: If a pool supervisor, specialist agent, or workspace service crashes mid-step, idempotency keys and persisted case checkpoints MUST allow clean resumption without duplicate registrations, duplicate clearance emails, or lost state.
- **Officer departing from agent recommendation**: If a human officer overrides an agent recommendation (e.g., approves despite a flagged minor deviation, or rejects despite a pass recommendation), the UI/API MUST block submission unless a written justification reason is recorded.
- **Cross-institution data leakage**: Divisional Secretariat officers MUST NOT see unrelated Local Authority internal deliberations once entitlement is done, and external clearance agencies MUST receive only site/plan extracts necessary for their statutory clearance.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001 (Canonical Orchestrator & State Machine)**: The system MUST maintain a single Orchestrator owning the canonical `Case` file, enforcing valid transitions across `DRAFT`, `SUBMITTED`, `ENTITLEMENT_CHECK`, `ENTITLEMENT_CONFIRMED`, `REGISTERED`, `UNDER_REVIEW`, `AWAITING_CLEARANCES`, `INSPECTION`, `DECISION_PENDING`, `APPROVED`, `REJECTED`, `ESCALATED_TO_UDA`, `UDA_DECISION`, `PERMIT_ISSUED`, `CONSTRUCTION`, `COC_REQUESTED`, `COC_INSPECTION`, `COC_ISSUED`, `DEVIATIONS_FOUND`, and side states `INFO_REQUESTED`, `PERMIT_EXPIRED`, `RENEWAL_REQUESTED`, and `APPEAL`.
- **FR-002 (Conditional State Land Routing)**: The Orchestrator MUST route cases through `ENTITLEMENT_CHECK -> ENTITLEMENT_CONFIRMED` if and only if `LandParcel.type` is `State permit` or `State grant`, bypassing those states for `private` land.
- **FR-003 (Five Independent Institutional Agent Pools)**: The system MUST organize AI agents into five independently scalable pools—(1) Intake, (2) Divisional Secretariat, (3) Local Authority Permit, (4) UDA Escalation, and (5) Conformity—each comprising a work queue, a Supervisor agent that assigns work, and the defined Specialist agents.
- **FR-004 (Strict Human Authority Boundary)**: No AI agent MUST be permitted to approve, reject, sign, issue a permit, or issue a CoC. Every statutory decision MUST require an authenticated named human officer (`HumanDecision`).
- **FR-005 (Mandatory Human Handover Conditions & Package)**: The system MUST hand over to a human officer whenever: (a) a decision approves/rejects/signs/issues anything, (b) a site inspection is required, (c) agent confidence is below the configured threshold, (d) rules conflict, are missing, or fall outside configuration, (e) the applicant appeals or disputes a finding, or (f) documents appear altered or identities mismatch. Every handover MUST include summary, evidence, cited rules, agent recommendation, confidence score, and available officer options.
- **FR-006 (Reasoned Override Enforcement)**: When a human officer departs from an agent's recommendation, the system MUST require and persist a non-empty written reason before recording the `HumanDecision`.
- **FR-007 (Versioned Per-Authority Configuration)**: All fees, thresholds, setbacks, street/building lines, plot coverage limits, height limits, required clearances, confidence thresholds, and statutory/SLA timelines MUST be stored in versioned per-Local-Authority `RuleSet` configurations, and every case evaluation MUST pin and log the exact `RuleSet` version applied.
- **FR-008 (Immutable Audit Trail & Citation Explainability)**: Every `AgentAction` and `HumanDecision` MUST be recorded immutably with actor, timestamp, inputs, outputs, `RuleSet` version, confidence score, and explicit rule/document citations.
- **FR-009 (Institutional RBAC & Data Protection)**: Access control MUST isolate views and actions by institution and officer role so each institution accesses only its permitted data slices, with configurable personal data retention/redaction rules.
- **FR-010 (Trilingual Applicant Experience)**: All applicant-facing checklists, portal forms, notifications, info requests, permits, deviation lists, and CoC outputs MUST support Sinhala (`si`), Tamil (`ta`), and English (`en`).
- **FR-011 (Manual Clearance & Notification Fallbacks)**: For institutions or external clearance agencies without an API, the system MUST support generating structured dispatch packets, automated SLA follow-up reminders, and manual officer recording/upload of responses.
- **FR-012 (Idempotency & Resumability)**: All queue jobs, agent invocations, notifications, and state transitions MUST use idempotency keys and durable checkpoints so retries never duplicate fees, clearances, or transitions.
- **FR-013 (Google ADK & Google Workspace Integration without Vertex AI)**: Agent pools MUST run on Google ADK using a non-Vertex AI model backend and integrate with Google Workspace services for document/case operations.
- **FR-014 (Greenfield Project Isolation)**: The system MUST be implemented as a standalone greenfield project under `permit-system/` (ignoring the unrelated `mtpf-prototype` files in the workspace root).
- **FR-015 (Custom Trilingual Portal + Google Workspace Integration)**: Applicant intake and officer human-review screens MUST be delivered via a dedicated trilingual (`si`/`ta`/`en`) web portal with role-scoped handover views, integrated with Google Workspace (Google Drive for case artifacts, Google Docs for committee papers/permits/CoC drafts, Google Sheets for institutional `RuleSet` config & ops registers, Gmail for notifications/clearance chasing/manual fallbacks, Google Calendar for inspection scheduling, and Google OAuth2 for identity).
- **FR-016 (Google ADK Python + Non-Vertex Backend)**: All five agent pools and their supervisors MUST be implemented using Python `google-adk` running on the Gemini Developer API (Google AI Studio API key via `google-genai`) or LiteLLM-compatible non-Vertex providers, with Vertex AI explicitly disabled at this stage.

### Key Entities

- **Case**: Canonical application record owning current state, pinned `RuleSet` version, Local Authority tenant, SLA timers, and links to all artifacts and audit logs.
- **Applicant**: Citizen/owner identity, contact preferences, preferred language (`si` | `ta` | `en`), and linked professional signatories (Chartered Architect, Chartered Engineer, Surveyor).
- **LandParcel**: Parcel identity, Local Authority jurisdiction, land tenure `type` (`private` | `State permit` | `State grant`), deed or LDO permit/grant reference, and survey plan reference.
- **Document**: Uploaded or generated artifact (application form, ID, rates receipt, location sketch, declarations, LDO permit/grant, survey plan, committee paper) with integrity hash and verification status.
- **Drawing**: Architectural/structural/as-built drawing submission, professional sign-off status, extracted metrics, and pre-check/as-built findings.
- **Clearance**: External agency clearance request (agency, trigger rule, channel API vs manual fallback, chase history, response document, status).
- **Inspection**: Scheduled site or CoC inspection (assignee, scheduled slot, checklist, officer findings, photos, pass/fail/deviations).
- **AgentAction**: Immutable log of an agent pool run (pool, agent role, idempotency key, inputs, outputs, confidence score, cited rules/documents, `RuleSet` version, timestamp).
- **HumanDecision**: Immutable statutory decision record (officer identity, role, gate name, agent recommendation referenced, decision outcome, override flag, mandatory departure reason, digital/recorded sign-off timestamp).
- **Permit**: Issued development permit (permit number, conditions, validity start/expiry dates, extension/renewal history, signed artifact link).
- **Certificate**: Issued Certificate of Conformity (CoC number, inspection link, deviation status, signed artifact link).
- **Notification**: Trilingual (`si`/`ta`/`en`) outbound communication (recipient, channel, template/locale, delivery status, idempotency key).
- **RuleSet**: Versioned, per-Local-Authority configuration (fees, setbacks, coverage, height, delegation thresholds, clearance triggers, confidence thresholds, SLA/validity timelines, effective dates).

## To Confirm with Institution *(Mandatory Regulatory Register)*

Because Sri Lankan planning regulations, fees, and timelines vary across Local Authorities and UDA declared areas, **no values are invented**. The following items MUST be confirmed with the target Local Authority, Divisional Secretariat, and UDA before production deployment:

1. **Fee Schedules (Local Authority)**: Application processing fee formulas (by floor area, land extent, or building category) and CoC inspection/issuance fees per Municipal Council / Urban Council / Pradeshiya Sabha.
2. **Delegation & Escalation Thresholds (UDA vs Local Authority)**: Exact floor area, number of storeys, building height, or special-use thresholds that mandate direct UDA Enforcement Division routing or Regional/Sub/Main Committee escalation.
3. **Planning & Building Parameters (`RuleSet`)**: Zoning rules, minimum front/rear/side setbacks, street lines and building lines, maximum plot coverage, Floor Area Ratio (FAR), maximum height, parking, and light/ventilation rules per zone and authority.
4. **External Clearance Matrix**: Exact list of conditions triggering referrals to CEA, NBRO, RDA, Coast Conservation (CCD), Irrigation/Agrarian Services, Fire Service, Aviation (CAASL), Archaeological Dept, CEB, NWSDB, etc.
5. **Statutory & SLA Timelines**: Maximum days for completeness check, Divisional Secretariat entitlement confirmation, external clearance responses/reminders, Local Authority permit decision, permit validity (prompt specifies 1 year extendable up to 2 more years if work started—confirm exact renewal proof requirements and grace periods), CoC inspection turnaround, and appeal filing window.
6. **Agent Confidence Thresholds**: Minimum confidence scores per document/check type (e.g., OCR/ID matching vs. drawing dimension screening) below which automatic handover to a human officer is enforced.
7. **Data Retention & PDPA Compliance Schedule**: Retention durations and anonymization/archival periods for applicant NIC/personal records, rejected cases, and expired permits under Sri Lanka Personal Data Protection Act (PDPA No. 9 of 2022) and Local Authority record rules.
8. **Signatory & Authentication Standards**: Acceptable legal signature/verification mechanism for Chartered Architects, Chartered Engineers, Surveyors, and approving officers (e.g., LankaSign / digital signatures vs. attested wet-ink scans + officer SSO).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001 (Zero Unauthorized Autonomous Decisions)**: 100% of statutory approvals, rejections, escalations, permit issuances, and CoCs in audit logs map to a verified `HumanDecision` by an authorised human officer; 0% executed solely by an AI agent.
- **SC-002 (Full Citation & Rule Versioning Traceability)**: 100% of agent findings and human handovers cite specific `RuleSet` version + clause IDs and source document IDs.
- **SC-003 (Zero Hard-Coded Regulatory Parameters)**: Onboarding a second Local Authority with different fees, setbacks, and clearance triggers requires only adding a new `RuleSet` configuration version with zero code changes.
- **SC-004 (Trilingual Parity)**: 100% of applicant-facing intake steps, status labels, info requests, and notifications render completely in Sinhala (`si`), Tamil (`ta`), and English (`en`) without untranslated keys.
- **SC-005 (Workflow Resumability)**: Simulated agent crashes or external API timeouts during any pool stage recover cleanly from persisted state without losing a case or duplicating fees/clearances/notifications.
- **SC-006 (Institutional Data Isolation)**: Cross-institution access attempts (e.g., Divisional Secretariat viewing UDA committee papers or unrelated LA cases) are blocked 100% of the time and logged.
- **SC-007 (End-to-End Scenario Coverage)**: All 5 canonical test scenarios—clean approval, State grant land, UDA escalation, rejection, and CoC with deviations—pass end-to-end verification in Phase 1/2 rollout.

## Assumptions

- Each participating institution (Local Authority, Divisional Secretariat, UDA) can designate named officer accounts with defined roles, even if external clearance agencies initially participate only via email/manual packet fallbacks.
- Google Workspace accounts (or Workspace-compatible OAuth2 + Drive/Gmail/Docs/Sheets/Calendar APIs) are available for the pilot Local Authority, and Gemini Developer API (AI Studio) or an approved non-Vertex model endpoint is permitted for development without Vertex AI.
- Phase 1 pilot targets one Local Authority with the Intake Pool and Local Authority Permit Pool first, followed by Divisional Secretariat, UDA Escalation, and Conformity pools in subsequent phases.
