---

description: "Actionable phased task list for Sri Lanka House Building Permit & CoC Case-Management System"
---

# Tasks: Sri Lanka House Building Permit & CoC Case-Management System

**Input**: Design documents from `/specs/001-sl-house-permit-system/`
**Prerequisites**: [plan.md](file:///D:/Permit-gov/specs/001-sl-house-permit-system/plan.md), [spec.md](file:///D:/Permit-gov/specs/001-sl-house-permit-system/spec.md), [research.md](file:///D:/Permit-gov/specs/001-sl-house-permit-system/research.md), [data-model.md](file:///D:/Permit-gov/specs/001-sl-house-permit-system/data-model.md), [contracts/](file:///D:/Permit-gov/specs/001-sl-house-permit-system/contracts/orchestrator-pools.openapi.yaml)

**Organization**: Tasks are grouped by user story (`US1`–`US5`) aligned with the 4-phase delivery plan (MVP = Phase 1 Setup + Phase 2 Foundational + Phase 3 US1 for 1 Local Authority with Intake & Permit Pools).

---

## Phase 1: Setup (Greenfield Project Structure under `permit-system/`)

**Purpose**: Initialize the standalone greenfield project ignoring unrelated `mtpf-prototype` workspace files.

- [ ] T001 Create greenfield `permit-system/` directory layout (`backend/`, `frontend/`, `docker-compose.yml`) per `plan.md`
- [ ] T002 Initialize Python `google-adk` & FastAPI project in `permit-system/backend/pyproject.toml` with `google-genai`, `sqlalchemy`, `alembic`, `arq`, `pydantic`, `google-api-python-client`, `pytest`
- [ ] T003 [P] Initialize React 19 + TypeScript + Vite + Tailwind + `i18next` frontend in `permit-system/frontend/package.json`
- [ ] T004 [P] Configure PostgreSQL 16, Redis 7, backend, pool workers, and frontend services in `permit-system/docker-compose.yml` and `permit-system/.env.example` (enforcing `GOOGLE_GENAI_USE_VERTEXAI=FALSE`)
- [ ] T005 [P] Configure Ruff/mypy/pytest in `permit-system/backend/pyproject.toml` and ESLint/Vitest/Playwright in `permit-system/frontend/package.json`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core Orchestrator, DB schema, non-Vertex ADK runtime, Google Workspace adapters, RBAC, and i18n scaffolding required before any user story.

**⚠️ CRITICAL**: No user story work begins until this phase is complete.

- [ ] T006 Implement SQLAlchemy ORM models for all 14 entities (`Authority`, `RuleSet`, `Applicant`, `LandParcel`, `Case`, `Document`, `Drawing`, `Clearance`, `Inspection`, `AgentAction`, `HumanDecision`, `Permit`, `Certificate`, `Notification`, `PoolJob`) in `permit-system/backend/src/domain/models.py`
- [ ] T007 Create initial Alembic migration with PostgreSQL append-only triggers on `AgentAction` / `HumanDecision` and `rationale` check constraint on departure in `permit-system/backend/alembic/versions/0001_initial_schema.py`
- [ ] T008 [P] Implement non-Vertex Gemini Developer API & LiteLLM provider factory (asserting `GOOGLE_GENAI_USE_VERTEXAI=FALSE` at startup) in `permit-system/backend/src/llm/provider.py`
- [ ] T009 [P] Define `WorkspacePort` interface and mock/local adapter for Drive, Docs, Sheets, Gmail, Calendar in `permit-system/backend/src/workspace/port.py` and `permit-system/backend/src/workspace/mock_adapter.py`
- [ ] T010 Implement live Google Workspace adapters (`Drive`, `Docs`, `Sheets`, `Gmail`, `Calendar`) using `google-api-python-client` in `permit-system/backend/src/workspace/google_adapter.py`
- [ ] T011 Implement deterministic `RuleSet` loader, validator, Google Sheets sync importer, and sample configurable seed (`PLACEHOLDER_CONFIRM_WITH_INSTITUTION`) in `permit-system/backend/src/domain/ruleset_engine.py` and `permit-system/backend/src/domain/seed_sample_ruleset.py`
- [ ] T012 [P] Implement Google OAuth2 auth & strict institutional RBAC middleware (`visibility_scope` + cross-institution 403 guards) in `permit-system/backend/src/orchestrator/rbac.py`
- [ ] T013 Implement Central Orchestrator state machine engine (transition table, optimistic `state_version` locking, transactional outbox, idempotency guard) in `permit-system/backend/src/orchestrator/state_machine.py`
- [ ] T014 [P] Implement shared ADK pool supervisor base runner, confidence scoring helper, prohibition guardrail callbacks, and HMAC callback client in `permit-system/backend/src/pools/common/base_supervisor.py`
- [ ] T015 [P] Implement trilingual (`en`, `si`, `ta`) notification & template renderer in `permit-system/backend/src/locales/renderer.py` and frontend i18n bundles in `permit-system/frontend/src/i18n/{en,si,ta}.json`
- [ ] T016 [P] Implement FastAPI app entrypoint, `/internal/pools/callbacks`, `/cases/{caseId}/handover`, and `/cases/{caseId}/decisions` endpoints in `permit-system/backend/src/orchestrator/app.py`
- [ ] T017 Write foundational unit tests for state transitions, departure rationale enforcement, no-Vertex check, RBAC isolation, and idempotent callback replay in `permit-system/backend/tests/unit/test_foundational.py`

**Checkpoint**: Foundation ready — user story phases can now proceed in priority order (or US2–US5 in parallel after US1).

---

## Phase 3: User Story 1 - Ordinary House Development Permit Intake & Local Authority Approval (Priority: P1) 🎯 MVP

**Goal**: Deliver the Phase 1 Pilot for one Local Authority covering Pool 1 (Intake) and Pool 3 (Local Authority Permit), manual clearance fallback, Technical Officer inspection, and Authorised Officer approval/rejection.

**Independent Test**: Run `test_clean_approval_private_land` (TC-01) and `test_rejection_and_tamper_mismatch` (TC-04) end-to-end with 1 Local Authority `RuleSet`, verifying zero autonomous agent approvals and full trilingual output.

### Tests for User Story 1

- [ ] T018 [P] [US1] Write OpenAPI & inter-pool queue schema contract tests in `permit-system/backend/tests/contract/test_orchestrator_pool_contracts.py`
- [ ] T019 [P] [US1] Write E2E scenario tests for TC-01 (Clean Approval) and TC-04 (Rejection & Tamper/Mismatch Halt) plus low-confidence handover in `permit-system/backend/tests/scenarios/test_us1_la_permit.py`

### Implementation for User Story 1

- [ ] T020 [P] [US1] Implement Pool 1 Intake agents (`document_checklist_agent`, `completeness_agent`, `plan_precheck_agent`) and `intake_supervisor` using `google-adk` in `permit-system/backend/src/pools/intake/agents.py`
- [ ] T021 [P] [US1] Implement Pool 1 ARQ worker entrypoint consuming `queue.intake` in `permit-system/backend/src/pools/intake/worker.py`
- [ ] T022 [P] [US1] Implement Pool 3 LA Permit specialists (`registration_agent`, `regulation_agent`, `clearance_agent`, `inspection_agent`, `decision_draft_agent`) and `la_permit_supervisor` in `permit-system/backend/src/pools/la_permit/agents.py`
- [ ] T023 [P] [US1] Implement Pool 3 ARQ worker entrypoint consuming `queue.la_permit` in `permit-system/backend/src/pools/la_permit/worker.py`
- [ ] T024 [US1] Implement Intake (`/cases`, `/cases/{id}/intake/run-precheck`, `/cases/{id}/submit`), Manual Clearance (`/clearances/{id}/manual-response`), Inspection (`/inspections/{id}/findings`), and Permit PDF issuance routes in `permit-system/backend/src/orchestrator/routes_permit.py`
- [ ] T025 [US1] Implement SLA clearance chase & notification worker in `permit-system/backend/src/orchestrator/scheduler.py`
- [ ] T026 [P] [US1] Build trilingual Applicant Intake & Case Tracker UI (`si`/`ta`/`en`) with professional signature confirmation in `permit-system/frontend/src/portal/IntakeWizard.tsx` and `permit-system/frontend/src/portal/CaseTracker.tsx`
- [ ] T027 [P] [US1] Build LA Technical Officer Inspection Workbench and LA Authorised Officer Decision Handover Workbench (enforcing departure rationale) in `permit-system/frontend/src/workbenches/LaTechnicalWorkbench.tsx` and `permit-system/frontend/src/workbenches/LaAuthorisedWorkbench.tsx`
- [ ] T028 [P] [US1] Build LA RuleSet Admin & Google Sheets sync UI in `permit-system/frontend/src/admin/RuleSetConsole.tsx`
- [ ] T029 [US1] Add Playwright E2E tests for trilingual intake and officer departure-reason gate in `permit-system/frontend/tests/us1_permit.spec.ts`

**Checkpoint**: Phase 1 Pilot MVP complete — 1 Local Authority processes private-land house permits E2E with mandatory human gates.

---

## Phase 4: User Story 2 - State Land Entitlement Verification via Divisional Secretariat (Priority: P2)

**Goal**: Enable `State permit` and `State grant` land applications to route conditionally through Pool 2 (Divisional Secretariat) and require DS Land Officer sign-off before LA registration.

**Independent Test**: Run `test_state_grant_entitlement_gate` (TC-02) confirming LA registration stays blocked until `HumanDecision = CONFIRM_ENTITLEMENT` and DS/LA views remain isolated.

### Tests for User Story 2

- [ ] T030 [P] [US2] Write E2E scenario test for TC-02 (`State grant` & `State permit` routing, arrears/conditions flag, DS Land Officer confirmation & refusal) in `permit-system/backend/tests/scenarios/test_us2_state_land.py`

### Implementation for User Story 2

- [ ] T031 [P] [US2] Implement Pool 2 DS agents (`entitlement_agent`, `conditions_agent`) and `ds_supervisor` using `google-adk` in `permit-system/backend/src/pools/divisional_secretariat/agents.py`
- [ ] T032 [P] [US2] Implement Pool 2 ARQ worker consuming `queue.ds` in `permit-system/backend/src/pools/divisional_secretariat/worker.py`
- [ ] T033 [US2] Wire conditional `SUBMITTED -> ENTITLEMENT_CHECK -> ENTITLEMENT_CONFIRMED -> REGISTERED` routing and DS-scoped `scoped_case_slice` projections in `permit-system/backend/src/orchestrator/state_machine.py`
- [ ] T034 [P] [US2] Build DS Land Officer Entitlement Verification Workbench in `permit-system/frontend/src/workbenches/DsLandOfficerWorkbench.tsx`

**Checkpoint**: State permit/grant cases verified by Divisional Secretariat independently of private-land cases.

---

## Phase 5: User Story 3 - UDA Escalation & Committee Decision Flow (Priority: P3)

**Goal**: Enable direct large-development Enforcement routing and LA-to-UDA escalations via Pool 4 (UDA Escalation), generating cited Google Docs committee papers and returning `UDA_DECISION` to the Local Authority.

**Independent Test**: Run `test_uda_escalation_and_return` (TC-03) verifying triage tier selection, committee paper generation, UDA human decision, and condition propagation into the LA Permit.

### Tests for User Story 3

- [ ] T035 [P] [US3] Write E2E scenario test for TC-03 (UDA escalation + direct Enforcement routing + return to LA) in `permit-system/backend/tests/scenarios/test_us3_uda_escalation.py`

### Implementation for User Story 3

- [ ] T036 [P] [US3] Implement Pool 4 UDA agents (`triage_agent`, `interpretation_agent`, `committee_paper_agent`) and `uda_supervisor` in `permit-system/backend/src/pools/uda_escalation/agents.py`
- [ ] T037 [P] [US3] Implement Pool 4 ARQ worker consuming `queue.uda` in `permit-system/backend/src/pools/uda_escalation/worker.py`
- [ ] T038 [US3] Wire `ESCALATED_TO_UDA -> UDA_DECISION -> APPROVED | REJECTED` and `direct_uda_enforcement` routing in `permit-system/backend/src/orchestrator/state_machine.py`
- [ ] T039 [P] [US3] Build UDA Director Enforcement & Committee Workbench in `permit-system/frontend/src/workbenches/UdaCommitteeWorkbench.tsx`

**Checkpoint**: UDA escalation & committee governance operational end-to-end.

---

## Phase 6: User Story 4 - Post-Construction Certificate of Conformity (CoC) & Deviation Handling (Priority: P4)

**Goal**: Enable post-construction CoC requests, Pool 5 as-built comparison against approved plans, CoC Inspector site sign-off, and trilingual Deviation Notice handling.

**Independent Test**: Run `test_coc_with_deviations_and_remediation` (TC-05) verifying deviation detection, CoC refusal, remediation resubmission, and final CoC issuance.

### Tests for User Story 4

- [ ] T040 [P] [US4] Write E2E scenario test for TC-05 (CoC with deviations -> remediation -> CoC issued) in `permit-system/backend/tests/scenarios/test_us4_coc.py`

### Implementation for User Story 4

- [ ] T041 [P] [US4] Implement Pool 5 Conformity agents (`as_built_comparison_agent`, `certificate_draft_agent`) and `conformity_supervisor` in `permit-system/backend/src/pools/conformity/agents.py`
- [ ] T042 [P] [US4] Implement Pool 5 ARQ worker consuming `queue.coc` in `permit-system/backend/src/pools/conformity/worker.py`
- [ ] T043 [US4] Implement `/cases/{id}/coc-request`, CoC inspection findings handler, and signed CoC PDF locking in `permit-system/backend/src/orchestrator/routes_coc.py`
- [ ] T044 [P] [US4] Build CoC Inspector Verification & Sign-Off Workbench in `permit-system/frontend/src/workbenches/CocInspectorWorkbench.tsx`

**Checkpoint**: Full building lifecycle from intake through CoC issuance complete.

---

## Phase 7: User Story 5 - Permit Expiry, Renewal, Info Requests, Appeals & Retention (Priority: P5)

**Goal**: Complete side-state lifecycle workflows (`INFO_REQUESTED`, `PERMIT_EXPIRED`, `RENEWAL_REQUESTED`, `APPEAL`) and PDPA retention/anonymization sweeps.

**Independent Test**: Verify timer-driven permit expiry, renewal extension validation (requiring work-started proof up to configured cap), `INFO_REQUESTED` resume, and appeal decision routing.

### Tests for User Story 5

- [ ] T045 [P] [US5] Write lifecycle tests for `INFO_REQUESTED` round-trip, `PERMIT_EXPIRED` -> `RENEWAL_REQUESTED`, `APPEAL`, and PDPA retention anonymization in `permit-system/backend/tests/scenarios/test_us5_lifecycle.py`

### Implementation for User Story 5

- [ ] T046 [US5] Implement `INFO_REQUESTED`, `/renewal-request`, `/appeal`, and permit expiry/extension validation endpoints in `permit-system/backend/src/orchestrator/routes_lifecycle.py`
- [ ] T047 [US5] Add permit validity expiry timer and PDPA retention anonymizer job in `permit-system/backend/src/orchestrator/scheduler.py`
- [ ] T048 [P] [US5] Add Applicant `INFO_REQUESTED` response, Renewal Request, and Appeal submission views in `permit-system/frontend/src/portal/LifecycleActions.tsx`

**Checkpoint**: All 5 user stories and side states independently functional.

---

## Phase 8: Polish & Cross-Cutting Verification

**Purpose**: Multi-authority onboarding verification, security/PDPA audit, and full `quickstart.md` validation.

- [ ] T049 [P] Seed second Local Authority `RuleSet` fixture and run multi-tenant zero-code-change verification test in `permit-system/backend/tests/scenarios/test_multi_authority_config.py`
- [ ] T050 [P] Add Clearance Agency external portal fallback view in `permit-system/frontend/src/workbenches/ClearancePortal.tsx`
- [ ] T051 Run full `quickstart.md` validation suite (`pytest`, `vitest`, `playwright`) and verify all Constitutional gates pass

---

## Dependencies & Execution Order

- **Phase 1 (Setup)** -> **Phase 2 (Foundational)** -> blocks all user stories.
- **Phase 3 (US1 - MVP)** runs immediately after Phase 2 and delivers a deployable Phase 1 Pilot for 1 Local Authority (Intake + LA Permit Pools).
- **Phases 4–7 (US2–US5)** can run sequentially in priority order or in parallel across engineers once Phase 2 is complete.
- **Phase 8 (Polish)** runs after desired phases complete.
