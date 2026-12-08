# Implementation Plan: Sri Lanka House Building Permit & CoC Case-Management System

**Branch**: `001-sl-house-permit-system` | **Date**: 2026-12-08 | **Spec**: [spec.md](file:///D:/Permit-gov/specs/001-sl-house-permit-system/spec.md)

**Input**: Feature specification from `/specs/001-sl-house-permit-system/spec.md` and Constitution v1.0.0 from `/.specify/memory/constitution.md`.

> **Workspace Note**: Per project direction, this is a standalone greenfield system located under `permit-system/`. Existing `mtpf-prototype` files (`apps/web`, root `package.json`, `docs/`) are ignored and untouched.

---

## Summary

Design and build a multi-institution, multi-agent case-management system for processing house development permits and Certificates of Conformity (CoC) in Sri Lanka. One deterministic **Central Orchestrator** (FastAPI + PostgreSQL) owns the `Case` state machine, mandatory human gates, SLA/validity timers, and immutable audit trail, while five independently scalable **Python Google ADK (`google-adk`) Agent Pools** (Intake, Divisional Secretariat, Local Authority Permit, UDA Escalation, Conformity) execute preparation, checking, drafting, and routing using the **Gemini Developer API (`google-genai`, no Vertex AI)** and **Google Workspace** (Drive, Docs, Sheets, Gmail, Calendar, OAuth2). No AI agent can approve, reject, sign, or issue a permit or CoC.

---

## Technical Context

**Language/Version**: Python 3.12+ (Backend Orchestrator, ADK Agent Pools), TypeScript 5.x / React 19 (Frontend Portal)
**Primary Dependencies**: `google-adk`, `google-genai` (`GOOGLE_GENAI_USE_VERTEXAI=FALSE`), FastAPI, Pydantic v2, SQLAlchemy 2.x + Alembic, ARQ (Redis queue/scheduler), `google-api-python-client` / `google-auth`, React + Vite + Tailwind + `i18next` (`si`/`ta`/`en`)
**Storage**: PostgreSQL 16 (canonical case state, versioned `RuleSet`, append-only `AgentAction` & `HumanDecision`, transactional outbox) + Redis 7 (pool queues & SLA timers) + Google Drive (case artifact files)
**Testing**: `pytest` + `pytest-asyncio` (state machine invariants, ADK mock/eval runner, RBAC & idempotency tests), Vitest + Playwright (human-review gate & trilingual UI tests)
**Target Platform**: Linux containers (Docker Compose for local/pilot; Cloud Run / VM without Vertex AI for deployment)
**Project Type**: Greenfield web application + distributed worker pools under `permit-system/`
**Performance Goals**: Interactive API & human handover loads < 500 ms p95; async ADK pool job queuing < 200 ms; resilient horizontal scaling per pool queue
**Constraints**: Zero Vertex AI; zero hard-coded Sri Lankan regulations/fees/thresholds/timelines; mandatory human sign-off on all statutory actions; `si`/`ta`/`en` parity; strict institutional RBAC; PDPA-aligned masking & retention
**Scale/Scope**: Pilot Phase 1 targets 1 Local Authority (Intake + LA Permit pools); architecture scales across Municipal/Urban Councils, Pradeshiya Sabhas, Divisional Secretariats, and UDA committees

---

## Constitution Check

*Pre-design and Post-design evaluation against [constitution.md](file:///D:/Permit-gov/.specify/memory/constitution.md):*

| Constitutional Mandate | How Plan Complies | Status |
|---|---|---|
| **I. Human Authority & Statutory Accountability** | ADK pools output structured drafts/recommendations only; FastAPI `HumanDecision` endpoints + DB constraints enforce officer identity, gate checks, and mandatory departure rationale (`>= 10` chars). | PASS |
| **II. Configuration Over Hard-Coded Regulation** | All checklists, fees, setbacks, height/coverage limits, escalation triggers, clearances, SLAs, and confidence thresholds live in versioned `RuleSet` (`JSONB` synced from validated Google Sheets). Unconfirmed values logged in "To Confirm with Institution". | PASS |
| **III. Institutional Pool Isolation & Orchestrator** | Central Orchestrator owns `Case.state`; 5 ADK pools consume RBAC-filtered `scoped_case_slice` jobs from separate queues (`queue.intake`, `queue.ds`, `queue.la_permit`, `queue.uda`, `queue.coc`). | PASS |
| **IV. Explainability, Audit Trail & Data Protection** | Append-only `AgentAction` & `HumanDecision` tables log actor, inputs, outputs, `RuleSet` version, confidence, and rule/document citations; NIC masked/encrypted; `visibility_scope` enforced on Drive proxies. | PASS |
| **V. Trilingual, Idempotency & Manual Fallbacks** | Portal & Gmail templates support `si`/`ta`/`en`; unique `idempotency_key` on `PoolJob`, `AgentAction`, `Notification`; first-class Gmail/upload manual fallback for non-API clearance agencies. | PASS |
| **Platform Mandate (ADK + Google Suite, No Vertex AI)** | Python `google-adk` + `google-genai` (`GOOGLE_GENAI_USE_VERTEXAI=FALSE` + `GOOGLE_API_KEY`) + Google Drive, Docs, Sheets, Gmail, Calendar, OAuth2 behind `WorkspacePort`. | PASS |

---

## Project Structure

### Documentation (`specs/001-sl-house-permit-system/`)

```text
specs/001-sl-house-permit-system/
├── spec.md                                    # Feature spec + To-Confirm register
├── plan.md                                    # This file (8 architectural deliverables)
├── research.md                                # ADK without Vertex, Workspace, stack + 2 alternatives
├── data-model.md                              # 14 entities, ERD, constraints, PDPA retention
├── quickstart.md                              # 5 canonical scenario verification runbook
├── checklists/requirements.md                 # Spec quality checklist
├── contracts/
│   ├── orchestrator-pools.openapi.yaml        # Portal, Orchestrator, Human Gates & Pool callbacks
│   └── inter-pool-events.schema.json          # RBAC-scoped queue dispatch contract
└── tasks.md                                   # Phased implementation tasks (/speckit-tasks)
```

### Source Code (`permit-system/` — Greenfield, Ignoring `mtpf-prototype`)

```text
permit-system/
├── docker-compose.yml                         # Postgres 16, Redis 7, Orchestrator, 5 Pool Workers, Web
├── backend/
│   ├── pyproject.toml
│   ├── alembic/                               # DB migrations & immutable audit triggers
│   ├── src/
│   │   ├── orchestrator/                      # FastAPI app, state machine, SLA timers, RBAC, outbox
│   │   ├── domain/                            # Models, RuleSet deterministic evaluator, exceptions
│   │   ├── workspace/                         # WorkspacePort + Google Drive/Docs/Sheets/Gmail/Cal adapters + Mock
│   │   ├── llm/                               # Non-Vertex Gemini Developer API & LiteLLM provider config
│   │   ├── pools/
│   │   │   ├── common/                        # Base supervisor runner, idempotency, confidence scorer, callbacks
│   │   │   ├── intake/                        # Pool 1: Checklist, Completeness, Plan Pre-Check
│   │   │   ├── divisional_secretariat/        # Pool 2: Entitlement, Conditions
│   │   │   ├── la_permit/                     # Pool 3: Registration, Regulation, Clearance, Inspection, Decision-Draft
│   │   │   ├── uda_escalation/                # Pool 4: Triage, Interpretation, Committee Paper
│   │   │   └── conformity/                    # Pool 5: As-Built Comparison, Certificate Draft
│   │   └── locales/                           # Trilingual notification & checklist templates (en, si, ta)
│   └── tests/
│       ├── unit/
│       ├── contract/
│       └── scenarios/                         # 5 canonical end-to-end workflow tests
└── frontend/
    ├── package.json
    └── src/
        ├── i18n/                              # en.json, si.json, ta.json (Noto Sans Sinhala/Tamil)
        ├── auth/                              # Google OAuth2 login & role session context
        ├── portal/                            # Applicant, Architect/Engineer, Surveyor intake & tracking
        ├── workbenches/                       # DS Land Officer, LA Technical, LA Authorised, UDA, CoC Inspector
        └── admin/                             # Versioned RuleSet & Google Sheets sync console
```

---

## Deliverable 1: Architecture Overview

```mermaid
flowchart TB
    subgraph Clients["Human Actors (Trilingual si/ta/en Portal & Google OAuth2)"]
        APP["Applicant / Chartered Architect / Engineer / Surveyor"]
        DSO["DS Land Officer"]
        LATO["LA Technical Officer"]
        LAAO["LA Authorised Officer"]
        UDA["UDA Director Enforcement & Committees"]
        COCI["CoC Inspector"]
        CAO["External Clearance Officer (Portal or Email Fallback)"]
    end

    subgraph Core["Central Control Plane (Deterministic — No Autonomous Statutory Decisions)"]
        API["FastAPI Gateway + Institutional RBAC"]
        ORCH["Central Orchestrator & Case State Machine"]
        RULES["Deterministic RuleSet Evaluator (Versioned per LA)"]
        TIMER["SLA, Chase & Permit Expiry/Renewal Scheduler"]
        OUTBOX["Transactional Outbox & Idempotency Guard"]
        DB[("PostgreSQL 16\nCases, RuleSets, Immutable AgentAction & HumanDecision")]
    end

    subgraph Queues["Independently Scalable Pool Queues (Redis / ARQ)"]
        Q1["queue.intake"]
        Q2["queue.ds"]
        Q3["queue.la_permit"]
        Q4["queue.uda"]
        Q5["queue.coc"]
    end

    subgraph Pools["5 Institutional Google ADK Agent Pools (Python google-adk)"]
        P1["Pool 1: Intake\nSupervisor + Checklist, Completeness, Plan Pre-Check"]
        P2["Pool 2: Divisional Secretariat\nSupervisor + Entitlement, Conditions"]
        P3["Pool 3: LA Permit\nSupervisor + Registration, Regulation, Clearance, Inspection, Decision-Draft"]
        P4["Pool 4: UDA Escalation\nSupervisor + Triage, Interpretation, Committee Paper"]
        P5["Pool 5: Conformity\nSupervisor + As-Built Comparison, Certificate Draft"]
    end

    subgraph LLM["Non-Vertex AI Model Layer"]
        GEMINI["Gemini Developer API (AI Studio Key)\nGOOGLE_GENAI_USE_VERTEXAI=FALSE"]
    end

    subgraph GWS["Google Workspace ('Google Suite') Integration Layer"]
        GDRIVE["Google Drive\nRBAC-Scoped Case Folders & Artifacts"]
        GDOCS["Google Docs\nCommittee Papers, Permits & CoC Drafts"]
        GSHEETS["Google Sheets\nRuleSet Staging & SLA Ops Trackers"]
        GMAIL["Gmail\nsi/ta/en Alerts & Manual Clearance Fallback"]
        GCAL["Google Calendar\nSite & CoC Inspection Slots"]
    end

    Clients --> API
    API <--> ORCH
    ORCH <--> RULES
    ORCH <--> DB
    ORCH --> OUTBOX
    TIMER <--> DB
    TIMER --> OUTBOX

    OUTBOX --> Q1 & Q2 & Q3 & Q4 & Q5
    Q1 --> P1
    Q2 --> P2
    Q3 --> P3
    Q4 --> P4
    Q5 --> P5

    P1 & P2 & P3 & P4 & P5 -->|Signed Callback Envelope| API
    P1 & P2 & P3 & P4 & P5 <--> GEMINI
    ORCH & P1 & P2 & P3 & P4 & P5 <--> GWS
```

### Key Architectural Boundaries
1. **Control vs. Assistance Separation**: Only the Central Orchestrator mutates `Case.state`. ADK Pools receive an RBAC-filtered `scoped_case_slice` and return a `PoolCallbackEnvelope` containing findings, citations, confidence score, and a recommendation—never a final approval or signed certificate.
2. **Independent Horizontal Scaling**: Each of the 5 ADK pools runs as an independent worker deployment reading its own Redis/ARQ queue, allowing Local Authorities or UDA queues to scale without coupling.
3. **No Vertex AI**: All ADK `LlmAgent` instances resolve models via `src/llm/provider.py` enforcing `GOOGLE_GENAI_USE_VERTEXAI=FALSE` and `GOOGLE_API_KEY` (with optional `LiteLlm` fallback).
4. **Google Workspace with Transactional Safety**: Google Sheets is a staging editor for `RuleSet` parameters that must be validated and published into PostgreSQL as an immutable checksummed version before any case uses it. Google Docs stores editable drafts, and signed PDFs are locked with SHA-256 checksums in PostgreSQL + Drive after `HumanDecision`.

---

## Deliverable 2: Agent Specifications (5 Supervisors + 15 Specialists)

Every agent uses Google ADK `output_schema` (Pydantic), deterministic `before_tool_callback` / `after_model_callback` guards (blocking any prohibited state-approval verbs), and a uniform confidence model:

$$\text{Confidence} = \min(\text{ExtractionConfidence}, \text{RuleCoverageScore}) \times \text{ConsistencyPenalty}$$

If any mandatory handover condition fires—confidence below `RuleSet.confidence_thresholds[agent]`, rule conflict/missing, outside configuration, suspected tampering/identity mismatch, site inspection required, appeal/dispute, or statutory decision—the Supervisor sets `handover_required = true` and routes to a human gate.

### Pool Supervisors (1 per Pool)

| Agent | Purpose | Inputs | Outputs | ADK Tools | Handover Conditions |
|---|---|---|---|---|---|
| **`intake_supervisor`** | Assigns checklist, completeness, and plan pre-check tasks; aggregates pre-check findings | `PoolJob` (`GENERATE_CHECKLIST` or `RUN_INTAKE_PRECHECK`), `scoped_case_slice` | `PoolCallbackEnvelope` (`INTAKE` summary, localized checklist, pre-check flags) | `dispatch_specialist`, `fetch_ruleset_slice`, `emit_callback` | Low OCR/plan confidence, suspected altered doc, identity/professional reg mismatch, applicant submission gate |
| **`ds_supervisor`** | Coordinates LDO entitlement & conditions verification for State permit/grant cases | `PoolJob` (`VERIFY_STATE_ENTITLEMENT`), LDO permit/grant docs, ID, survey plan | `PoolCallbackEnvelope` (`DIVISIONAL_SECRETARIAT` entitlement recommendation) | `dispatch_specialist`, `fetch_ds_records`, `emit_callback` | **Always** hands over to DS Land Officer (`STATUTORY_DECISION_REQUIRED`) |
| **`la_permit_supervisor`** | Sequences registration, regulation eval, clearances, inspection prep, and decision drafting | `PoolJob` (`REGISTER_AND_EVALUATE_PERMIT`, `CHASE_CLEARANCES`, `PREPARE_INSPECTION`, `DRAFT_LA_DECISION`) | `PoolCallbackEnvelope` per LA stage | `dispatch_specialist`, `schedule_calendar`, `emit_callback` | Site inspection required (`INSPECTION`), decision gate (`DECISION_PENDING`), low confidence, rule conflict, direct UDA threshold |
| **`uda_supervisor`** | Coordinates escalation triage, regulation/precedent retrieval, and committee paper drafting | `PoolJob` (`TRIAGE_AND_DRAFT_UDA_PAPER`), LA dossier, escalation reasons | `PoolCallbackEnvelope` with UDA routing level + Docs committee paper ID | `dispatch_specialist`, `create_gdoc_draft`, `emit_callback` | **Always** hands over to Director Enforcement or UDA Committee (`STATUTORY_DECISION_REQUIRED`) |
| **`conformity_supervisor`** | Coordinates as-built comparison and CoC/deviation drafting | `PoolJob` (`COMPARE_AS_BUILT_AND_DRAFT_COC`), approved permit/drawings, as-built evidence | `PoolCallbackEnvelope` with variance report + CoC/deviation draft ID | `dispatch_specialist`, `create_gdoc_draft`, `emit_callback` | **Always** hands over to CoC Inspector (`SITE_INSPECTION_REQUIRED` + `STATUTORY_DECISION_REQUIRED`) |

> **Supervisor System Prompt Pattern**: `"You are the {PoolName} Supervisor Agent in a Sri Lankan building-permit case-management system. Coordinate your specialist agents using ADK tools, enforce RuleSet v{ruleset_version}, verify every finding cites a rule_id and document_id, and compute aggregate confidence. You NEVER approve, reject, sign, or issue any permit or certificate. Always hand over to the designated human gate when confidence < threshold, documents conflict, rules are missing, or a statutory decision is required."`

---

### Pool 1: Intake Pool (Applicant-Facing)

#### 1. `document_checklist_agent`
- **Purpose**: Produces a localized (`si`/`ta`/`en`) document and fee checklist tailored to `LandParcel.type` (`private`, `State permit`, `State grant`) and the governing Local Authority `RuleSet`.
- **Inputs**: `authority_id`, `land_type`, `preferred_language`, `ward_or_zone`, `RuleSet.checklist_matrix`.
- **Outputs**: Localized checklist items (`doc_type`, mandatory flag, description, sample guidance), estimated fee formula explanation, cited `RuleSet` version/clauses.
- **ADK Tools**: `get_checklist_rules(authority_id, land_type)`, `translate_and_render_template(template_key, lang)`.
- **System Prompt**: `"Generate an accurate, applicant-friendly checklist in {preferred_language} strictly from RuleSet {ruleset_version}. Do not invent documents, fees, or timelines not present in the RuleSet; mark unconfigured items as institutional confirmation pending."`
- **Confidence Scoring**: `1.0` when all `land_type` checklist keys exist in `RuleSet`; drops to `0.4` if `ward_or_zone` or `land_type` rules are missing.
- **Handover Conditions**: Missing checklist rules in `RuleSet` -> escalate to LA admin/officer (`OUTSIDE_CONFIGURATION`).

#### 2. `completeness_agent`
- **Purpose**: Verifies uploaded intake bundle (application form, signed architectural/structural drawings, approved survey plan, deed or LDO permit/grant, ID, rates receipt, location sketch, declarations) for presence, legibility, signature metadata, identity consistency, and tamper signals.
- **Inputs**: `document_refs` (Drive PDFs/images + SHA-256), `declared_applicant_name`, `survey_plan_no`, `deed_or_instrument_no`, `architect_reg_no`, `engineer_reg_no`.
- **Outputs**: Per-document status (`VERIFIED | MISSING | UNREADABLE | MISMATCH | TAMPER_SUSPECTED`), extracted key fields, confidence score, localized (`si`/`ta`/`en`) remediation list if incomplete.
- **ADK Tools**: `inspect_document_multimodal(drive_file_id)`, `verify_file_integrity(sha256)`, `cross_check_identities(extracted_fields, declared_fields)`.
- **System Prompt**: `"Inspect each uploaded document without guessing unreadable text. Cross-check owner name, NIC/ID, survey plan number, lot number, and professional signatures against declared metadata. Flag any mismatch, missing signature, or visual tampering evidence with exact document_id and page citations."`
- **Confidence Scoring**: Mean weighted OCR legibility & field match score across mandatory documents (`0.0–1.0`); forced `<= 0.50` if any critical field (`NIC`, `survey_plan_no`, `deed_or_instrument_no`) is unreadable or mismatched.
- **Handover Conditions**: Suspected alteration or identity mismatch -> immediate officer review (`SUSPECTED_TAMPERING_OR_IDENTITY_MISMATCH`); missing/unreadable docs -> return `INFO_REQUESTED` draft to applicant; confidence `< threshold` -> officer verification; complete bundle -> Applicant & Architect/Engineer signature confirmation gate.

#### 3. `plan_precheck_agent`
- **Purpose**: Screens submitted architectural drawings against configured planning & building regulations and lists likely non-compliances *before* formal submission so applicants can fix issues early.
- **Inputs**: `Drawing` PDFs/images, `declared_metrics`, `RuleSet.zoning_setbacks`, `RuleSet.height_coverage_limits`, `RuleSet.uda_escalation_thresholds`.
- **Outputs**: Pre-check report listing likely issues (`PASS | LIKELY_NON_COMPLIANCE | UNVERIFIED`), discrepancy flags between drawing visuals and `declared_metrics`, likely UDA direct-routing flag, cited `rule_id`s, confidence score.
- **ADK Tools**: `extract_drawing_metrics_multimodal(drive_file_id)`, `evaluate_ruleset_metrics(ruleset_id, metrics)`.
- **System Prompt**: `"Screen the submitted house plan against the Local Authority RuleSet. Compare extracted dimensions against applicant-declared metrics. Cite the exact rule_id for every likely violation. Clarify that this is an advisory pre-check only—not an approval."`
- **Confidence Scoring**: Penalized by drawing resolution, missing scale bar, or discrepancy `> 5%` between multimodal extraction and `declared_metrics`.
- **Handover Conditions**: Drawing/declared metric discrepancy or confidence `< threshold` -> flag for Architect confirmation & Technical Officer review; direct UDA threshold triggered -> notify applicant & flag `direct_uda_enforcement`.

---

### Pool 2: Divisional Secretariat Pool (State Permit / Grant Land Only)

#### 4. `entitlement_agent`
- **Purpose**: Verifies LDO permit or grant validity, holder identity (and succession/transfer endorsements if applicable), survey plan reference alignment, and any outstanding annual payments/arrears.
- **Inputs**: `LDO_PERMIT` / `LDO_GRANT` doc, `SURVEY_PLAN`, `APPLICANT_ID`, DS ledger/register query output (or manual register extract).
- **Outputs**: Entitlement verification summary (`ENTITLED | ARREARS_DUE | IDENTITY_MISMATCH | UNVERIFIED`), arrears amount (if any in DS record), cited document sections, confidence score.
- **ADK Tools**: `extract_ldo_instrument(drive_file_id)`, `query_ds_ledger(instrument_no)` (supports manual register upload fallback), `match_holder_identity(...)`.
- **System Prompt**: `"Verify State land entitlement strictly from the submitted LDO permit/grant, survey plan, applicant ID, and Divisional Secretariat register extract. Never assume succession or fee clearance without documented proof. Hand over to the Land Officer for final confirmation."`
- **Confidence Scoring**: Based on instrument legibility, survey plan lot match, holder NIC match, and ledger freshness.
- **Handover Conditions**: **Always** hands over to DS Land Officer (`STATUTORY_DECISION_REQUIRED`); immediate red-flag if `IDENTITY_MISMATCH`, `TAMPER_SUSPECTED`, or `ARREARS_DUE`.

#### 5. `conditions_agent`
- **Purpose**: Extracts special covenants/conditions from the State permit or grant (e.g., residential-only restriction, non-alienation/subdivision restrictions, buffer/reservation clauses) and compares them against the proposed house plans.
- **Inputs**: Extracted LDO permit/grant clauses, `Drawing.declared_metrics`, `LandParcel.extent_perches`, `RuleSet.ldo_condition_rules`.
- **Outputs**: Condition-by-condition matrix (`COMPLIANT | CONFLICT | REQUIRES_DS_INTERPRETATION`), cited instrument clause + drawing metric, confidence score.
- **ADK Tools**: `parse_ldo_conditions(drive_file_id)`, `check_house_against_conditions(conditions, proposed_metrics)`.
- **System Prompt**: `"Compare the proposed house use, footprint, and subdivision status against every clause in the LDO permit or grant. Flag any conflict or ambiguous handwritten endorsement for the Divisional Secretariat Land Officer."`
- **Confidence Scoring**: Drops below threshold whenever handwritten endorsements, vernacular legal phrasing uncertainty, or conflicting clauses exist.
- **Handover Conditions**: **Always** bundled into DS Land Officer handover; conflicts or low confidence highlighted as `RULE_CONFLICT_OR_MISSING` / `CONFIDENCE_BELOW_THRESHOLD`.

---

### Pool 3: Local Authority Permit Pool

#### 6. `registration_agent`
- **Purpose**: Creates the formal Local Authority case file, generates the sequential institutional `case_ref`, creates the Drive folder structure, and calculates the exact processing fee from `RuleSet.fee_formula`.
- **Inputs**: `Case` (`SUBMITTED` or `ENTITLEMENT_CONFIRMED`), `RuleSet.fee_formula`, `Drawing.declared_metrics`, `LandParcel`.
- **Outputs**: Assigned `case_ref`, computed `processing_fee_lkr` breakdown with cited fee schedule clause, Drive folder ID, payment notice draft (`si`/`ta`/`en`).
- **ADK Tools**: `allocate_case_reference(authority_id)`, `calculate_fee_from_ruleset(ruleset_id, metrics)`, `provision_drive_case_folder(authority_id, case_ref)`.
- **System Prompt**: `"Compute the processing fee deterministically using RuleSet {ruleset_version}. Never invent fee tiers. If the application falls outside configured fee categories, flag OUTSIDE_CONFIGURATION for the Local Authority officer."`
- **Confidence Scoring**: `1.0` if deterministic formula matches; `0.0` (`OUTSIDE_CONFIGURATION`) if building category/area falls outside `RuleSet`.
- **Handover Conditions**: Fee formula missing/outside config -> officer determination; otherwise routes to `REGISTERED` once fee confirmation recorded.

#### 7. `regulation_agent`
- **Purpose**: Performs formal regulatory compliance evaluation of zoning, front/rear/side setbacks, street lines, building lines, plot coverage, FAR, height, and ventilation against the pinned Local Authority `RuleSet`, and checks whether UDA direct escalation thresholds are met.
- **Inputs**: `Drawing`, `LandParcel` (zone, street width, survey plan), `RuleSet.zoning_setbacks`, `RuleSet.height_coverage_limits`, `RuleSet.uda_escalation_thresholds`.
- **Outputs**: Structured compliance table (`rule_id`, `clause`, `required_value`, `proposed_value`, `status: PASS | FAIL | CONFLICT | MISSING`), `uda_escalation_recommended` boolean + reason, confidence score.
- **ADK Tools**: `run_deterministic_regulation_check(ruleset_id, drawing_metrics, parcel_data)`, `verify_survey_street_line(drive_file_id)`.
- **System Prompt**: `"Evaluate the application strictly using the deterministic RuleSet tool outputs and survey plan measurements. Cite every rule_id and document_id. If any rule is missing, conflicting, or triggers a UDA threshold, state it explicitly."`
- **Confidence Scoring**: Weighted by survey plan readability, street-line clarity, and absence of missing `RuleSet` zone parameters.
- **Handover Conditions**: Rule conflict/missing, outside configuration, confidence `< threshold`, or large-development / non-compliance UDA trigger.

#### 8. `clearance_agent`
- **Purpose**: Identifies required external clearances from `RuleSet.clearance_triggers` (e.g., environmental, landslide, coastal, road, fire, water/power), dispatches requests (via API or Gmail PDF packet fallback), chases overdue clearances per SLA, and parses returned clearance conditions.
- **Inputs**: `LandParcel`, `Drawing`, `RuleSet.clearance_triggers`, `RuleSet.sla_timelines_days`, `Clearance` records.
- **Outputs**: List of `Clearance` requests created/chased, extracted agency conditions (`CONDITIONAL`), clearance readiness status, confidence score.
- **ADK Tools**: `determine_required_clearances(ruleset_id, parcel, drawing)`, `dispatch_clearance_packet(clearance_id, channel)`, `send_gmail_chase(clearance_id)`, `extract_clearance_response(drive_file_id)`.
- **System Prompt**: `"Determine mandatory clearances strictly from RuleSet {ruleset_version}. Dispatch via configured API or manual Gmail PDF packet fallback. Track deadlines and extract all agency conditions verbatim with document citations. Never waive a clearance on your own."`
- **Confidence Scoring**: `1.0` for rule-matched triggers; OCR confidence on scanned agency response letters (`< threshold` triggers human verification).
- **Handover Conditions**: Agency rejects clearance, imposes complex conditions, response scan is low-confidence, or SLA max-chase breached -> officer handover (`STATUTORY_DECISION_REQUIRED` / `OUTSIDE_CONFIGURATION`).

#### 9. `inspection_agent`
- **Purpose**: Schedules the Technical Officer's pre-permit site inspection on Google Calendar and prepares a site-specific inspection checklist highlighting measurements and flags from `regulation_agent` and `clearance_agent`.
- **Inputs**: `Case`, `Drawing`, `LandParcel`, `regulation_agent` findings, Technical Officer availability (Google Calendar), `RuleSet`.
- **Outputs**: `Inspection` record (`calendar_event_id`, `scheduled_start/end`), tailored field checklist (items to verify on-site: boundary pegs, street line, neighbouring structures, slope/drainage), confidence score.
- **ADK Tools**: `find_officer_calendar_slots(officer_id, window)`, `book_calendar_inspection(...)`, `build_site_checklist(findings, ruleset_id)`.
- **System Prompt**: `"Prepare an objective, verifiable site inspection checklist anchored to the drawings, survey plan, and regulation findings. Propose calendar slots without overriding officer availability."`
- **Confidence Scoring**: `1.0` when calendar slot and checklist items build cleanly; lower if parcel location sketch is unclear (`< threshold` flags officer to confirm directions).
- **Handover Conditions**: **Always** hands over to Technical Officer to conduct physical inspection and record `Inspection` findings (`SITE_INSPECTION_REQUIRED`).

#### 10. `decision_draft_agent`
- **Purpose**: Synthesizes intake verification, DS entitlement (if State land), `regulation_agent` findings, external `Clearance` responses/conditions, and Technical Officer `Inspection` findings into a cohesive recommendation package (`APPROVE | REJECT | ESCALATE_TO_UDA | REQUEST_INFO`) with reasons and cited rules, plus a draft decision letter / permit conditions in Google Docs.
- **Inputs**: All `AgentAction` outputs, `Clearance` records, `Inspection.officer_findings`, `RuleSet`.
- **Outputs**: Handover dossier (`summary`, `evidence`, `cited_rules`, `recommendation`, `confidence_score`, `available_options`), Google Doc draft ID.
- **ADK Tools**: `aggregate_case_dossier(case_id)`, `create_gdoc_draft(template_key, dossier)`.
- **System Prompt**: `"Assemble an impartial, citation-backed recommendation for the Local Authority Authorised Officer. Present both supporting and adverse findings clearly. Draft the permit or refusal notice in Google Docs marked DRAFT—NEVER mark it approved or signed."`
- **Confidence Scoring**: Minimum across upstream `AgentAction` scores and inspection clarity; downgraded if any clearance is conditional or rules conflict.
- **Handover Conditions**: **Always** hands over to LA Authorised Officer (`STATUTORY_DECISION_REQUIRED` at `DECISION_PENDING`).

---

### Pool 4: UDA Escalation Pool

#### 11. `triage_agent`
- **Purpose**: Classifies an escalated case (large development direct to UDA Enforcement Division, regulatory variance, missing rule, or policy dispute) and routes it to the configured UDA decision tier (`Director Enforcement`, `Regional Committee`, `UDA Sub Committee`, or `Main Committee`).
- **Inputs**: Escalation trigger from LA Authorised Officer or `regulation_agent`, `RuleSet.uda_escalation_thresholds`, `Case` metrics.
- **Outputs**: UDA issue classification, target UDA tier, urgency/SLA category, cited delegation rule, confidence score.
- **ADK Tools**: `classify_uda_escalation(ruleset_id, metrics, escalation_reasons)`.
- **System Prompt**: `"Classify the escalated issue and recommend the exact UDA authority level according to configured delegation thresholds. If classification is ambiguous between committees, hand over to Director Enforcement for routing confirmation."`
- **Confidence Scoring**: `1.0` on deterministic threshold match; `< threshold` when qualitative policy conflict is cited.
- **Handover Conditions**: Ambiguous tier routing -> Director Enforcement confirmation; otherwise proceeds to `interpretation_agent`.

#### 12. `interpretation_agent`
- **Purpose**: Retrieves applicable UDA planning regulations, gazetted circulars, and anonymized prior UDA committee decisions with exact citations to inform committee deliberation.
- **Inputs**: Escalation issue classification, `RuleSet`, UDA regulatory knowledge base & anonymized precedent index.
- **Outputs**: Regulatory & precedent brief (`applicable_clauses`, `precedent_cases`, `variance_analysis`, `risk_notes`), confidence score.
- **ADK Tools**: `search_uda_regulations(query, zone)`, `search_precedent_decisions(issue_type, zone)`.
- **System Prompt**: `"Retrieve strictly verified UDA regulations and prior anonymized committee precedents matching the escalated issue. Cite exact regulation sections and precedent IDs; never fabricate legal citations or policy circulars."`
- **Confidence Scoring**: Based on retrieval relevance and clause exactness (`< threshold` if no direct precedent or conflicting circulars found).
- **Handover Conditions**: Conflicting/missing circulars flagged explicitly in committee paper (`RULE_CONFLICT_OR_MISSING`).

#### 13. `committee_paper_agent`
- **Purpose**: Drafts the formal UDA Committee Paper / Director Enforcement submission in Google Docs summarizing site context, LA findings, officer inspection results, cited regulations, precedents, and structured decision options.
- **Inputs**: `triage_agent` output, `interpretation_agent` brief, LA dossier, `Inspection` findings.
- **Outputs**: Formatted Google Doc committee paper draft (`docs_doc_id`), structured handover package (`summary`, `evidence`, `cited_rules`, `options`), confidence score.
- **ADK Tools**: `create_gdoc_draft(template="uda_committee_paper", payload)`.
- **System Prompt**: `"Draft a structured, neutral UDA Committee Paper with full citations to LA findings, site inspection observations, and UDA regulations. Present clear options (Approve with conditions, Approve with variance, Reject, Return to LA for info) for the human decision-makers."`
- **Confidence Scoring**: Propagated minimum confidence from triage & interpretation; checks template completeness.
- **Handover Conditions**: **Always** hands over to UDA Director Enforcement or Committee (`STATUTORY_DECISION_REQUIRED`).

---

### Pool 5: Conformity Pool (After Construction)

#### 14. `as_built_comparison_agent`
- **Purpose**: Compares applicant-submitted as-built drawings, completion declarations, and georeferenced construction photos against the approved permit drawings and all permit/clearance/UDA conditions.
- **Inputs**: Approved `Drawing` + `Permit.conditions`, newly submitted `AS_BUILT` drawings & photos, `RuleSet.coc_tolerances`.
- **Outputs**: Variance matrix (`item`, `approved_spec`, `as_built_observed`, `delta`, `within_configured_tolerance`, `severity`), condition-compliance checklist, confidence score.
- **ADK Tools**: `compare_drawings_multimodal(approved_drive_id, as_built_drive_id)`, `check_permit_conditions(permit_id, evidence)`.
- **System Prompt**: `"Compare as-built evidence strictly against the approved permit plans and conditions. List every measurable difference and unverified condition with document citations. Never declare a building compliant on your own—a CoC Inspector must verify on site."`
- **Confidence Scoring**: Penalized by missing elevation photos, unclear dimension labels, or unverified concealed conditions (e.g., drainage/septic setback).
- **Handover Conditions**: **Always** requires CoC Inspector on-site verification (`SITE_INSPECTION_REQUIRED`); flags deviations or low confidence prominently.

#### 15. `certificate_draft_agent`
- **Purpose**: Prepares either a draft Certificate of Conformity (when pre-check + CoC Inspector field findings pass) or a structured trilingual (`si`/`ta`/`en`) List of Deviations Notice in Google Docs.
- **Inputs**: `as_built_comparison_agent` variance matrix, CoC Inspector `Inspection.officer_findings`, `Permit`, `Applicant.preferred_language`.
- **Outputs**: Google Doc draft (`COC_DRAFT` or `DEVIATION_NOTICE_DRAFT`), structured handover package for CoC Inspector final signature.
- **ADK Tools**: `create_gdoc_draft(template, payload)`, `render_trilingual_deviation_list(deviations, lang)`.
- **System Prompt**: `"Draft the Certificate of Conformity or Deviation Notice strictly from the CoC Inspector's verified on-site findings and approved permit conditions. Mark all outputs DRAFT until signed by the human CoC Inspector."`
- **Confidence Scoring**: `1.0` when all inspector checklist items map cleanly to draft fields; `< threshold` if inspector notes contain unresolved ambiguities.
- **Handover Conditions**: **Always** hands over to CoC Inspector for final signature or refusal (`STATUTORY_DECISION_REQUIRED`).

---

## Deliverable 3: Case State Machine Transition Table

Central **Orchestrator** owns all transitions (`expected_state_version` optimistic locking + transactional audit log).

| # | Current State | Trigger / Event | Guard Condition | Next State | Owner / Gate | Side Effects |
|---|---|---|---|---|---|---|
| 1 | `DRAFT` | `RUN_INTAKE_PRECHECK` | Applicant/Architect uploaded docs; valid `RuleSet` pinned | `DRAFT` (updated findings) | Intake Pool | Logs `AgentAction`; shows localized remediation or ready-to-submit |
| 2 | `DRAFT` | `HUMAN_SUBMIT` | `applicant_confirmed=true`, `architect_signed=true`, `engineer_signed` (if required by `RuleSet`), no unresolved tamper flag | `SUBMITTED` | Human Gate: Applicant + Architect/Eng | Locks intake snapshot; pins `RuleSet` version; records `HumanDecision` |
| 3 | `SUBMITTED` | `ROUTE_AFTER_SUBMIT` | `LandParcel.type IN ('State permit', 'State grant')` | `ENTITLEMENT_CHECK` | Orchestrator -> DS Pool | Enqueues `VERIFY_STATE_ENTITLEMENT` to `queue.ds` |
| 4 | `SUBMITTED` | `ROUTE_AFTER_SUBMIT` | `LandParcel.type == 'private'` | `REGISTERED` | Orchestrator -> LA Pool | Enqueues `REGISTER_AND_EVALUATE_PERMIT` to `queue.la_permit` |
| 5 | `ENTITLEMENT_CHECK` | `DS_CONFIRM` | DS Land Officer `HumanDecision = CONFIRM_ENTITLEMENT` | `ENTITLEMENT_CONFIRMED` | Human Gate: DS Land Officer | Records immutable `HumanDecision`; notifies LA Pool |
| 6 | `ENTITLEMENT_CHECK` | `DS_REFUSE` | DS Land Officer `HumanDecision = REFUSE_ENTITLEMENT` (+ rationale) | `REJECTED` | Human Gate: DS Land Officer | Trilingual rejection notice sent via Gmail/Portal |
| 7 | `ENTITLEMENT_CONFIRMED` | `ADVANCE_TO_LA` | DS entitlement verified | `REGISTERED` | Orchestrator -> LA Pool | Enqueues `REGISTER_AND_EVALUATE_PERMIT` to `queue.la_permit` |
| 8 | `REGISTERED` | `REGISTRATION_COMPLETE` | `case_ref` assigned & `fee_paid == true` & `direct_uda_enforcement == false` | `UNDER_REVIEW` | LA Pool (`registration_agent` + payment) | Triggers `regulation_agent` |
| 9 | `REGISTERED` | `DIRECT_UDA_ROUTE` | `case_ref` assigned & `fee_paid == true` & `direct_uda_enforcement == true` | `ESCALATED_TO_UDA` | Orchestrator -> UDA Pool | Routes large development directly to `queue.uda` (Enforcement Div) |
| 10 | `UNDER_REVIEW` | `CLEARANCES_REQUIRED` | `regulation_agent` finished; `len(required_clearances) > 0` | `AWAITING_CLEARANCES` | LA Pool (`clearance_agent`) | Dispatches API / Gmail manual packets; sets chase timers |
| 11 | `UNDER_REVIEW` | `NO_CLEARANCES_NEEDED` | `regulation_agent` finished; `len(required_clearances) == 0` | `INSPECTION` | LA Pool (`inspection_agent`) | Books Calendar slot & prepares checklist |
| 12 | `AWAITING_CLEARANCES` | `ALL_CLEARANCES_RESOLVED` | All required `Clearance.status IN ('APPROVED','CONDITIONAL','WAIVED_BY_OFFICER')` | `INSPECTION` | Orchestrator -> LA Pool | Enqueues `PREPARE_INSPECTION` |
| 13 | `AWAITING_CLEARANCES` | `CLEARANCE_REJECTED_OR_TIMEOUT` | Any `Clearance.status == 'REJECTED'` or SLA breach escalated | `DECISION_PENDING` | LA Pool (`decision_draft_agent`) | Prepares refusal/escalation handover for Authorised Officer |
| 14 | `INSPECTION` | `INSPECTION_RECORDED` | Technical Officer submits `Inspection` findings (`PASSED` or `ISSUES_FOUND`) | `DECISION_PENDING` | Human Gate: Technical Officer | Enqueues `DRAFT_LA_DECISION` -> builds handover |
| 15 | `DECISION_PENDING` | `LA_APPROVE` | Authorised Officer `HumanDecision = APPROVE` (+ rationale if override) | `APPROVED` | Human Gate: LA Authorised Officer | Records signed `HumanDecision`; generates final Permit PDF |
| 16 | `DECISION_PENDING` | `LA_REJECT` | Authorised Officer `HumanDecision = REJECT` (+ rationale) | `REJECTED` | Human Gate: LA Authorised Officer | Records `HumanDecision`; sends trilingual refusal notice |
| 17 | `DECISION_PENDING` | `LA_ESCALATE` | Authorised Officer `HumanDecision = ESCALATE` (or auto-trigger confirmed) | `ESCALATED_TO_UDA` | Human Gate -> UDA Pool | Enqueues `TRIAGE_AND_DRAFT_UDA_PAPER` to `queue.uda` |
| 18 | `ESCALATED_TO_UDA` | `UDA_DECIDE` | Director Enforcement or Committee records `HumanDecision` | `UDA_DECISION` | Human Gate: UDA | Returns `UDA_DECISION` dossier to governing LA Pool |
| 19 | `UDA_DECISION` | `APPLY_UDA_APPROVAL` | `UDA_DECISION.outcome == 'APPROVE'` | `APPROVED` | Orchestrator -> LA Pool | LA Authorised Officer executes issuance per UDA directive |
| 20 | `UDA_DECISION` | `APPLY_UDA_REJECTION` | `UDA_DECISION.outcome == 'REJECT'` | `REJECTED` | Orchestrator -> LA Pool | Sends trilingual refusal citing UDA decision |
| 21 | `APPROVED` | `ISSUE_PERMIT` | Final Permit PDF checksummed & stored in Drive | `PERMIT_ISSUED` | Orchestrator | Sets `valid_until` from `RuleSet`; schedules expiry reminders |
| 22 | `PERMIT_ISSUED` | `START_CONSTRUCTION` | Applicant notifies work commencement (or first inspection/milestone) | `CONSTRUCTION` | Applicant / Orchestrator | Tracks ongoing permit validity window |
| 23 | `CONSTRUCTION` | `REQUEST_COC` | Applicant submits as-built evidence & signed completion declaration | `COC_REQUESTED` | Applicant -> Conformity Pool | Enqueues `COMPARE_AS_BUILT_AND_DRAFT_COC` to `queue.coc` |
| 24 | `COC_REQUESTED` | `AS_BUILT_SCREENED` | `as_built_comparison_agent` finishes & Calendar slot booked | `COC_INSPECTION` | Conformity Pool | Hands over comparison matrix + checklist to CoC Inspector |
| 25 | `COC_INSPECTION` | `COC_APPROVE` | CoC Inspector `HumanDecision = ISSUE_COC` | `COC_ISSUED` | Human Gate: CoC Inspector | Locks signed CoC PDF in Drive; notifies applicant (`si`/`ta`/`en`) |
| 26 | `COC_INSPECTION` | `COC_DEVIATIONS` | CoC Inspector `HumanDecision = REFUSE_COC` with deviation list | `DEVIATIONS_FOUND` | Human Gate: CoC Inspector | Sends trilingual Deviation Notice; allows remediation re-request |
| 27 | `DEVIATIONS_FOUND` | `RESUBMIT_COC` | Applicant uploads remediation evidence | `COC_REQUESTED` | Applicant -> Conformity Pool | Re-runs comparison & schedules re-inspection |

### Side States (`INFO_REQUESTED`, `PERMIT_EXPIRED`, `RENEWAL_REQUESTED`, `APPEAL`)

| Side State | Entry Condition | Exit Trigger & Guard | Target State | Owner |
|---|---|---|---|---|
| `INFO_REQUESTED` | Any officer/gate selects `REQUEST_INFO` (or intake completeness fails post-submit) | Applicant uploads requested docs/clarifications & confirms; `return_state` restored | `return_state` (e.g., `ENTITLEMENT_CHECK`, `UNDER_REVIEW`, `DECISION_PENDING`) | Applicant -> Orchestrator |
| `PERMIT_EXPIRED` | Scheduler detects `now > Permit.valid_until` in `PERMIT_ISSUED` or `CONSTRUCTION` without active renewal | Applicant submits renewal (if within grace/work-started rules) OR new application | `RENEWAL_REQUESTED` (if eligible) or terminal | Orchestrator Timer |
| `RENEWAL_REQUESTED` | Applicant submits `RenewalRequestPayload` with work-started proof before max extension cap | LA Authorised Officer `HumanDecision = APPROVE_RENEWAL` (extends up to configured max, e.g., 2 yrs) or `REJECT_RENEWAL` | `CONSTRUCTION` / `PERMIT_ISSUED` or `PERMIT_EXPIRED` | Human Gate: LA Authorised Officer |
| `APPEAL` | Applicant submits `APPEAL` within configured window after `REJECTED` or `DEVIATIONS_FOUND` | Designated appellate officer/UDA committee records `APPEAL_DECISION` | `UNDER_REVIEW` / `APPROVED` / `REJECTED` / `DEVIATIONS_FOUND` | Human Gate: Appellate Authority |

---

## Deliverable 4: Human Review Screens

Every officer screen enforces institutional RBAC, presents the standardized **Handover Card** (`Summary`, `Evidence`, `Cited Rules`, `Agent Recommendation + Confidence Badge`, `Available Options`), and blocks overriding the recommendation without a written rationale.

| Role | Screen / Workbench | What They See | What They Can Do |
|---|---|---|---|
| **Applicant, Architect, Engineer, Surveyor** | Trilingual Intake & Case Tracker (`si`/`ta`/`en`) | Dynamic checklist for land type & LA; Completeness & Plan Pre-Check issue list with rule citations; payment breakdown; live timeline; `INFO_REQUESTED` tasks; permit expiry countdown | Upload docs/drawings; confirm professional sign-off & submit; respond to info requests; submit CoC as-built evidence; request permit renewal; file appeal |
| **Land Officer (Divisional Secretariat)** | DS Entitlement Verification Queue | *Scoped slice only*: Applicant masked ID/name, `LandParcel` (LDO permit/grant, survey plan), Entitlement & Conditions agent matrix, arrears check, confidence score, tampering/mismatch alerts | `Confirm Entitlement`, `Refuse Entitlement` (with reason), `Request Info` (`INFO_REQUESTED`), upload manual ledger extract; mandatory rationale if departing from agent recommendation |
| **Technical Officer (Local Authority)** | Site Inspection Workbench | Scheduled Google Calendar slot, Inspection Agent checklist, approved drawings & survey plan side-by-side, `regulation_agent` flagged items | Record field measurements, upload geo/site photos, check off items, mark `PASSED` or `ISSUES_FOUND`, add notes |
| **Authorised Officer (Local Authority)** | Permit Decision & Clearances Console | Complete handover package: fee & registration status, DS entitlement confirmation (if State land), `regulation_agent` table, `Clearance` statuses (plus manual-fallback upload), Technical Officer inspection findings, `decision_draft_agent` Google Doc draft & confidence | `Approve & Sign Permit`, `Reject` (reason required), `Escalate to UDA` (tier suggestion), `Request Info`, record manual clearance responses, approve/reject `RENEWAL_REQUESTED`; mandatory departure reason |
| **Clearance Agency Officer** | Clearance Portal / Email Packet | Only site plan, location sketch, and agency-relevant drawing sheets (no private deeds/NICs) | Submit `APPROVED` / `CONDITIONAL` / `REJECTED` + conditions PDF (or reply via Gmail manual fallback) |
| **UDA Director Enforcement & Committees** | UDA Escalation & Committee Workbench | Triage classification (Enforcement vs Regional/Sub/Main Committee), `interpretation_agent` regulation & precedent citations, editable Google Doc Committee Paper draft, full LA dossier | Re-route committee tier (Director), record `UDA_DECISION` (`Approve` with conditions, `Reject`, `Return for Info`), attach committee minutes |
| **CoC Inspector** | CoC Verification & Sign-Off Screen | Approved permit & conditions vs As-Built Comparison agent variance matrix, uploaded photos, Google Calendar inspection slot, CoC / Deviation Notice Google Doc draft | Record on-site CoC measurements & photos, `Sign & Issue CoC` (`COC_ISSUED`) or `Refuse with Deviations` (`DEVIATIONS_FOUND`) |
| **LA RuleSet Admin** | Configuration & Sheets Sync Console | Current/draft `RuleSet` versions, Google Sheets import diff preview, validation errors, `To Confirm` missing fields indicator | Sync from Google Sheets, validate schema, publish new immutable `RuleSet` version (effective date) |

---

## Deliverable 5: Data Schema & Inter-Pool API Contracts

- **Canonical Data Schema & ERD**: Defined in [data-model.md](file:///D:/Permit-gov/specs/001-sl-house-permit-system/data-model.md) covering `Authority`, `RuleSet`, `Applicant`, `LandParcel`, `Case`, `Document`, `Drawing`, `Clearance`, `Inspection`, `AgentAction`, `HumanDecision`, `Permit`, `Certificate`, `Notification`, and `PoolJob`.
- **REST & Handover API Contracts**: Defined in [orchestrator-pools.openapi.yaml](file:///D:/Permit-gov/specs/001-sl-house-permit-system/contracts/orchestrator-pools.openapi.yaml).
- **Queue Dispatch Contract**: Defined in [inter-pool-events.schema.json](file:///D:/Permit-gov/specs/001-sl-house-permit-system/contracts/inter-pool-events.schema.json) enforcing RBAC-filtered `scoped_case_slice` and `idempotency_key`.

---

## Deliverable 6: Recommended Tech Stack & Two Alternatives

*(Full comparative analysis in [research.md](file:///D:/Permit-gov/specs/001-sl-house-permit-system/research.md))*

1. **Recommended**: **Python 3.12+ / FastAPI + Python `google-adk` + Gemini Developer API (`GOOGLE_GENAI_USE_VERTEXAI=FALSE`) + PostgreSQL 16 + Redis/ARQ + React 19/TypeScript (`i18next` `si`/`ta`/`en`) + Google Workspace (Drive, Docs, Sheets, Gmail, Calendar, OAuth2)**.
   - *Why*: Deterministic statutory state machine & RBAC in FastAPI/Postgres; mature Python `google-adk` pools; native multimodal drawing screening via AI Studio without Vertex AI; Google Sheets/Docs/Drive/Gmail/Calendar leverage existing institutional habits while Postgres guards immutability.
2. **Alternative 1 (Enterprise Durable Workflow)**: **TypeScript `@google/adk` + NestJS + Temporal.io + Next.js + PostgreSQL + Google Workspace**.
   - *Trade-off*: Native multi-year durable timers in Temporal, but younger TS ADK ecosystem and heavier Phase 1 ops footprint.
3. **Alternative 2 (Workspace-First Low-Code)**: **Google Forms + Sheets/AppSheet + Apps Script + Cloud Run `google-adk` sidecar**.
   - *Trade-off*: Minimal custom UI build, but weak multi-institution RBAC isolation, weak atomic override-reason enforcement, and limited trilingual dynamic UX.

---

## Deliverable 7: Phased Delivery Plan

| Phase | Scope | Pools & Capabilities | Exit Criteria |
|---|---|---|---|
| **Phase 1 (MVP Pilot)** | **1 Pilot Local Authority** (private land ordinary house permits) | **Orchestrator Core** + **Pool 1 (Intake)** + **Pool 3 (LA Permit)** + Manual Gmail/upload clearance fallback + Trilingual Portal (`si`/`ta`/`en`) + Drive/Sheets/Gmail/Calendar/OAuth2 + Mock Workspace adapter | Clean approval & rejection cases pass E2E; zero autonomous agent approvals; onboarding a 2nd `RuleSet` needs zero code changes |
| **Phase 2** | **State Land Integration** | **Pool 2 (Divisional Secretariat)** + DS Land Officer workbench + LDO ledger/upload fallback + `ENTITLEMENT_CHECK` / `ENTITLEMENT_CONFIRMED` routing | State grant & State permit cases route to DS first, enforce Land Officer gate, and isolate DS/LA views |
| **Phase 3** | **UDA Escalation & Permit Lifecycle** | **Pool 4 (UDA Escalation)** + Director Enforcement & Committee Workbench + Google Docs Committee Papers + `PERMIT_EXPIRED` / `RENEWAL_REQUESTED` / `APPEAL` | Escalated & direct-UDA cases produce cited committee papers, return `UDA_DECISION`, and handle renewals/appeals |
| **Phase 4** | **Conformity (CoC) & Scale-Out** | **Pool 5 (Conformity / CoC)** + CoC Inspector workbench + multi-authority rollout + optional live APIs for clearance agencies (CEB/NWSDB/CEA) | CoC pass & CoC with deviations pass E2E; multi-authority tenants run concurrently with strict isolation |

---

## Deliverable 8: Test Plan & 5 Canonical Sample Cases

*(Runnable verification steps documented in [quickstart.md](file:///D:/Permit-gov/specs/001-sl-house-permit-system/quickstart.md))*

### 1. Canonical Scenario Matrix

| # | Sample Case | Key Input Conditions | Expected State Path | Mandatory Human Gates Exercised | Key Assertions |
|---|---|---|---|---|---|
| **TC-01** | **Clean Approval (Private Land)** | `LandParcel.type = "private"`, complete signed docs in `si`, metrics within `RuleSet` limits, 1 simulated clearance | `DRAFT` -> `SUBMITTED` -> `REGISTERED` -> `UNDER_REVIEW` -> `AWAITING_CLEARANCES` -> `INSPECTION` -> `DECISION_PENDING` -> `APPROVED` -> `PERMIT_ISSUED` | Applicant Submit + Architect Sign -> Technical Officer `PASSED` -> Authorised Officer `APPROVE` | Fee calculated from `RuleSet`; `ENTITLEMENT_CHECK` skipped; Permit PDF checksummed; trilingual notification queued; 100% actions cite `RuleSet` version |
| **TC-02** | **State Grant Land Case** | `LandParcel.type = "State grant"`, valid LDO grant + survey plan, 1 special residential-use condition, zero arrears | `DRAFT` -> `SUBMITTED` -> `ENTITLEMENT_CHECK` -> `ENTITLEMENT_CONFIRMED` -> `REGISTERED` -> ... -> `PERMIT_ISSUED` | Applicant Submit -> **DS Land Officer `CONFIRM_ENTITLEMENT`** -> LA gates | LA `REGISTERED` blocked until `HumanDecision = CONFIRM_ENTITLEMENT`; DS officer cannot access unrelated LA internal notes |
| **TC-03** | **Escalation to UDA** | Private land exceeding configured LA floor-area/setback threshold (or officer escalates variance) | `...` -> `DECISION_PENDING` -> `ESCALATED_TO_UDA` -> `UDA_DECISION` -> `APPROVED` -> `PERMIT_ISSUED` | LA Authorised Officer `ESCALATE` -> **UDA Committee `APPROVE` with conditions** -> LA issuance | Triage routes to configured UDA level; Committee Paper Doc generated with citations; UDA conditions copied to `Permit.conditions` |
| **TC-04** | **Rejection (Rule Violation / Mismatch)** | Case A: Survey lot mismatch (`TAMPER/MISMATCH`); Case B: Unresolved setback violation & Authorised Officer rejects | Case A: Halts at pre-submit/review handover; Case B: `DECISION_PENDING` -> `REJECTED` | Officer reviews flagged mismatch/violation -> records `REJECT` with mandatory reasons | Automated progression blocked on identity mismatch; `HumanDecision` logs reasons + cited `rule_id`s; trilingual refusal notice sent |
| **TC-05** | **CoC with Deviations** | `CONSTRUCTION` case submits as-built evidence with rear setback deviation exceeding configured tolerance | `CONSTRUCTION` -> `COC_REQUESTED` -> `COC_INSPECTION` -> `DEVIATIONS_FOUND` -> (remediated) -> `COC_REQUESTED` -> `COC_INSPECTION` -> `COC_ISSUED` | **CoC Inspector `REFUSE_COC`** -> (later) `ISSUE_COC` | `as_built_comparison_agent` flags exact clause/delta; Deviation Notice generated in applicant's language; CoC only issued after inspector sign-off |

### 2. Cross-Cutting Non-Functional Test Cases
- **Override Rationale Enforcement**: `POST /decisions` departing from agent recommendation without `rationale` (`>= 10` chars) returns `422`.
- **Low-Confidence Handover**: Blurred survey plan yielding `confidence_score < RuleSet.threshold` forces `handover_required = true`.
- **Idempotency & Crash Recovery**: Replaying the same `PoolJob` or `PoolCallbackEnvelope` `idempotency_key` twice produces zero duplicate `AgentAction` rows, fees, or Gmail dispatches.
- **RBAC Boundary**: DS officer token requesting `GET /cases/{la_private_case_id}/handover` returns `403`.
- **No Vertex AI Check**: Automated startup assertion fails boot if `GOOGLE_GENAI_USE_VERTEXAI` is `true` or Vertex SDKs are imported.

---

## Consolidated "To Confirm with Institution" Register

No Sri Lankan statutory numbers are invented in code or config. Pilot onboarding requires confirming and entering the following into the authority's `RuleSet` sheet:
1. Local Authority fee formulas (application, inspection, CoC, renewal) per Municipal/Urban Council / Pradeshiya Sabha.
2. UDA delegation thresholds (floor area, storeys, height, large-development direct Enforcement Division trigger, and Regional vs Sub vs Main Committee cutoffs).
3. Zone-specific setbacks, street/building lines, plot coverage, FAR, height limits, and CoC acceptable dimensional tolerances.
4. External clearance referral triggers & agencies (CEA, NBRO, RDA, CCD, Fire, Aviation, Irrigation/Agrarian, CEB, NWSDB).
5. Statutory/SLA timelines (completeness review, DS entitlement turn-around, clearance chase intervals, LA decision SLA, exact renewal proof & grace periods beyond 1-year base / up to 2-year extension, appeal filing window).
6. Per-agent confidence score thresholds for automatic human handover.
7. PDPA No. 9 of 2022 personal data retention & anonymization durations.
8. Acceptable professional/officer signature attestation standard (digital certificate vs attested wet-ink + Google OAuth2).
