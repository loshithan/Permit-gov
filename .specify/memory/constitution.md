<!--
Sync Impact Report
- Version change: template (unratified) -> 1.0.0 (initial ratification)
- Modified principles: Replaced template placeholders with 5 core domain & architectural principles
- Added sections: Platform & Technology Mandates, Delivery & Institutional Governance
- Removed sections: None
- Deferred / Follow-up TODOs: None (regulatory values intentionally tracked per-spec in "To Confirm with Institution")
-->
# Sri Lanka Building Permit & CoC Case-Management System Constitution

## Core Principles

### I. Human Authority & Statutory Accountability (NON-NEGOTIABLE)
Agents prepare, check, draft, and route; humans decide. No AI agent may approve, reject, sign, issue a development permit, or issue a Certificate of Conformity (CoC). Every statutory decision MUST be executed by an authenticated, named human officer and recorded as an immutable `HumanDecision`. Handover to a human officer is mandatory whenever a decision approves/rejects/signs/issues anything, a site inspection is required, agent confidence falls below the configured threshold, rules conflict or fall outside configuration, an applicant appeals or disputes a finding, or altered documents / identity mismatches are suspected. Every handover MUST present summary, evidence, cited rules, agent recommendation with confidence, and available options; officers departing from an agent recommendation MUST record a written reason.

### II. Configuration Over Hard-Coded Regulation (NON-NEGOTIABLE)
All statutory thresholds, fees, timelines, setbacks, street/building lines, plot coverage limits, height limits, clearance matrices, and escalation triggers vary by Local Authority (Municipal Council, Urban Council, Pradeshiya Sabha) and UDA delegation rules, and change over time. They MUST be stored in versioned, per-institution `RuleSet` configuration and NEVER hard-coded in agent instructions or workflow code. Engineers and agents MUST NOT invent Sri Lankan regulations, fees, thresholds, or statutory timelines; any unverified domain value MUST be tracked explicitly in a "To Confirm with Institution" register until supplied by the governing authority.

### III. Institutional Pool Isolation & Orchestrator Ownership
One central Orchestrator owns the canonical `Case` file, enforces the case state machine and mandatory human gates, tracks SLA timers, dispatches applicant notifications, and manages permit validity, expiry, and renewal. Each participating institution operates an isolated, independently scalable Agent Pool (Intake, Divisional Secretariat, Local Authority Permit, UDA Escalation, Conformity) consisting of an institutional queue, one Supervisor agent, and domain Specialist agents. Strict institutional Role-Based Access Control (RBAC) MUST ensure each institution and officer role accesses only the case slices, documents, and actions required for its statutory mandate.

### IV. Explainability, Immutable Audit Trail & Data Protection
Every `AgentAction` and `HumanDecision` MUST produce an append-only audit entry capturing actor identity (agent ID/version or named human officer), timestamp, structured inputs, structured outputs, `RuleSet` version evaluated, confidence score (where applicable), and explicit citations to the governing rule clause and source document. Personal data collection, storage, access, and retention MUST enforce data minimization, institution-scoped visibility, and configurable statutory retention/redaction policies aligned with Sri Lankan personal data protection requirements.

### V. Trilingual Accessibility, Idempotency & Manual Fallbacks
All applicant-facing checklists, forms, status updates, deviation notices, permits, CoCs, and notifications MUST support Sinhala (`si`), Tamil (`ta`), and English (`en`). Every workflow step, queue consumer, and inter-pool handoff MUST be idempotent and resumable so no case is lost or duplicated if an agent or external service fails. Where an external clearance agency or authority lacks an electronic API, the system MUST provide a first-class manual fallback workflow (generating dispatch packets, tracking SLA reminders, and capturing officer-uploaded responses) without stalling the state machine.

## Platform & Technology Mandates

- **Agent Framework**: All agent pools and supervisors MUST be built using Google Agent Development Kit (ADK).
- **No Vertex AI (Current Phase)**: Vertex AI MUST NOT be used at the current stage. ADK agents MUST run against non-Vertex backends (e.g., Gemini Developer API via Google AI Studio key or approved non-Vertex providers) with clean provider abstraction so future migration remains non-invasive.
- **Google Workspace ("Google Suite") Integration**: Core document, communication, configuration, and scheduling workflows MUST leverage Google Workspace capabilities (such as Drive for structured case artifacts, Gmail for notifications/clearance chasing/manual fallbacks, Docs for committee papers and certificate drafts, Sheets for institutional rule/fee configuration and ops registers, Calendar for inspection scheduling, and Google OAuth2 for identity) with abstraction boundaries that preserve auditability and RBAC.
- **Independent Pool Scaling & Contracts**: Inter-pool communication MUST occur solely through typed, versioned orchestrator contracts rather than direct cross-pool database or prompt coupling.

## Delivery & Institutional Governance

- **Spec-Driven Delivery**: All architecture, schema, agent contracts, and code MUST follow the Spec-Kit workflow (`constitution` → `specify` → `clarify` → `plan` → `tasks` → `implement`). Downstream plans and implementations MUST pass a Constitution Check before proceeding.
- **Phased Rollout**: Delivery MUST begin with a pilot scope covering one Local Authority together with the Intake Pool and Local Authority Permit Pool, before expanding to Divisional Secretariat (State land), UDA Escalation, and Conformity (CoC) pools.
- **Verification Discipline**: Every state transition, human gate enforcement, confidence-threshold fallback, and institutional RBAC boundary MUST be covered by automated tests alongside end-to-end scenario tests (clean approval, State grant land, UDA escalation, rejection, and CoC with deviations).

## Governance

This Constitution supersedes all conflicting technical choices, ad-hoc prompts, or prototype shortcuts. Any deviation (e.g., introducing Vertex AI or bypassing a human gate) requires an explicit Constitutional Amendment documented in this file with rationale, migration impact, and user sign-off. Versioning follows `MAJOR.MINOR.PATCH`: `MAJOR` for backward-incompatible governance or statutory-gate changes, `MINOR` for new principles or expanded platform mandates, and `PATCH` for clarifications.

**Version**: 1.0.0 | **Ratified**: 2026-12-08 | **Last Amended**: 2026-12-08
