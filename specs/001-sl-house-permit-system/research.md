# Technical Research & Stack Evaluation: Sri Lanka Building Permit & CoC System

**Date**: 2026-12-08 | **Spec**: [spec.md](file:///D:/Permit-gov/specs/001-sl-house-permit-system/spec.md)

## 1. Google ADK Without Vertex AI

### Decision
Use **Python `google-adk`** paired with the **Gemini Developer API (`google-genai` SDK via Google AI Studio API key, `GOOGLE_GENAI_USE_VERTEXAI=FALSE`)**, with a thin model-provider factory supporting **LiteLLM** (`google-adk` built-in `LiteLlm` wrapper) for non-Google or self-hosted fallback models.

### Rationale
- Python `google-adk` is the reference ADK implementation supporting hierarchical multi-agent composition (`LlmAgent`, `SequentialAgent`, `LoopAgent`, `ParallelAgent`), `ToolContext` state/artifact injection, structured Pydantic `output_schema`, `before_tool_callback` / `after_model_callback` guardrails, and native session/runner persistence.
- Setting `GOOGLE_GENAI_USE_VERTEXAI=FALSE` with `GOOGLE_API_KEY` runs all Gemini calls directly through the Gemini Developer API (AI Studio) — **zero Vertex AI SDKs, endpoints, IAM, or GCP project dependencies required at this stage**.
- Using ADK's `BaseLlm` / `LiteLlm` abstraction lets any sensitive institutional step (e.g., NIC or State-grant PII extraction) swap to an on-prem/local model if required by future PDPA policy without rewriting agent logic.

### Alternatives Evaluated
1. **TypeScript `@google/adk`**: Good if standardizing purely on Node/TS, but Python has stronger ecosystem support for PDF geometry/image preprocessing (`pypdf`, `pdf2image`, `Pillow`), deterministic rule engines (`pydantic`, `json-logic`), and ADK workflow primitives.
2. **Direct `google-genai` calls without ADK**: Rejected because the Constitution mandates Google ADK and multi-agent pool supervisor/specialist coordination with standardized tool/callback guardrails.

---

## 2. Google Workspace ("Google Suite") Integration Architecture

### Decision
Integrate Google Workspace via dedicated **Institutional Workspace Adapters** (OAuth2 for user/officer identity + Service Account / Delegated OAuth tokens for institutional storage and mail) with an interface boundary (`WorkspacePort`) that also supports a local/mock adapter for offline automated tests:

| Google Workspace App | System Role | Governance & Isolation Guard |
|---|---|---|
| **Google Drive** | Structured case folders (`/{AuthorityCode}/{CaseRef}/intake`, `/drawings`, `/clearances`, `/permits`, `/coc`) | Per-institution Drive permissions; sensitive docs stored with SHA-256 hash in PostgreSQL; no open public links |
| **Google Docs** | Templated generation of Decision Letters, UDA Committee Papers, Deviation Notices, and CoC drafts | Agents populate **drafts only**; final PDF snapshot locked & checksummed only after `HumanDecision` sign-off |
| **Google Sheets** | Authoritative human-editable staging sheets for per-authority `RuleSet` parameters (fees, setbacks, clearances) & SLA ops trackers | Synced into PostgreSQL as immutable **versioned `RuleSet` snapshots** after admin validation — runtime agents never read unvalidated live cells mid-case |
| **Gmail** | Trilingual (`si`/`ta`/`en`) applicant notifications, `INFO_REQUESTED` alerts, and **manual-fallback clearance dispatch/chasing** to agencies without APIs | Every outbound/inbound email logged in `Notification` / `Clearance` with idempotency message keys |
| **Google Calendar** | Scheduling site inspections (`INSPECTION`) and CoC inspections (`COC_INSPECTION`) on Technical Officer / CoC Inspector calendars | Officer availability & slot confirmation recorded in PostgreSQL `Inspection` |
| **Google Identity (OAuth2 / OIDC)** | Authentication for Local Authority, Divisional Secretariat, UDA, and applicant users | Identity token mapped to internal RBAC `OfficerAccount` / `ApplicantAccount` institutional scopes |

### Rationale
- Sri Lankan Local Authorities and Divisional Secretariats often already operate with spreadsheets, emails, and document templates; surfacing `RuleSet` templates in Google Sheets and Committee Papers/CoC drafts in Google Docs dramatically lowers institutional adoption friction while PostgreSQL enforces ACID state, immutable audit logs, and strict RBAC.
- Isolating Google Workspace behind `WorkspacePort` guarantees deterministic unit/integration testing without live Google API credentials and prevents Workspace outage from corrupting case state.

---

## 3. Recommended Tech Stack vs. Two Alternatives

### Recommended Stack (Selected)
- **Orchestrator & Core API**: **Python 3.12+ / FastAPI + Pydantic v2** — enforces the state machine, human-gate invariants, RBAC middleware, and outbox/idempotency guarantees deterministically (LLMs never mutate case state directly).
- **Agent Pools Runtime**: **Python `google-adk` + Gemini Developer API (`google-genai`, no Vertex AI)** — 5 independently deployable worker pools consuming typed queue jobs (`PoolJob`).
- **Database & Durable Queue**: **PostgreSQL 16** (canonical entities, append-only `AgentAction` / `HumanDecision` audit tables, transactional outbox) + **Redis / ARQ (or Celery / Dramatiq)** for per-pool independent scaling queues (`queue.intake`, `queue.ds`, `queue.la_permit`, `queue.uda`, `queue.coc`) and SLA timers.
- **Frontend Portal**: **React 19 + TypeScript + Vite + Tailwind CSS + i18next (`si` / `ta` / `en` with Noto Sans Sinhala / Noto Sans Tamil)** — dedicated Applicant Portal + Role-Scoped Officer Review Workbenches + RuleSet Admin Console.
- **Document & Drawing Pre-Check Pipeline**: Deterministic `RuleSet` evaluator in Python + Gemini multimodal vision over PDF/image drawings for metric extraction, always cross-checked against structured applicant/architect form values with confidence scoring.

**Why Recommended**: Strictly separates deterministic statutory control (PostgreSQL + FastAPI state machine + versioned `RuleSet` evaluator) from AI assistance (`google-adk` pools), supports independent pool scaling via separate worker queues, meets all non-functional requirements (auditability, RBAC, `si`/`ta`/`en`, resumability), and integrates cleanly with Google Workspace without Vertex AI.

### Alternative 1: TypeScript Monorepo + Temporal Workflow Engine
- **Stack**: NestJS/Fastify + Temporal.io (durable orchestrator) + `@google/adk` (TypeScript) + PostgreSQL + Next.js + Google Workspace APIs.
- **Pros**: Temporal provides battle-tested multi-year durable timers (1–3 year permit validity/renewal), retries, and saga compensation natively; single-language TypeScript stack.
- **Cons / Why Not Primary**: `@google/adk` is younger than Python `google-adk`, Temporal adds significant operational infrastructure complexity for a single-LA Phase 1 pilot, and PDF/CAD/vision preprocessing libraries are weaker in Node than Python. (Note: Temporal can still replace the Redis/PostgreSQL timer worker in Phase 3+ without changing domain contracts.)

### Alternative 2: Google Workspace-First / Low-Code Architecture
- **Stack**: Google Forms (intake) + Google Sheets & AppSheet (officer queues & approvals) + Google Apps Script (orchestrator triggers) + Cloud Run Python `google-adk` microservice (AI agents) + Drive/Docs/Gmail/Calendar.
- **Pros**: Fastest initial setup for a resource-constrained Local Authority with zero custom frontend hosting.
- **Cons / Why Not Primary**: Cannot cleanly enforce strict multi-institution RBAC (Sheets sharing is coarse), struggles to mandate non-empty departure reasons on overrides atomically, lacks transactional append-only audit guarantees, and provides weak trilingual (`si`/`ta`/`en`) dynamic validation UX.

---

## 4. Key Architectural Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| **LLM hallucinating dimensions or regulatory thresholds** | Invalid pre-check or regulation advice | Deterministic Python `RuleSet` engine computes pass/fail from extracted + form-confirmed metrics; LLM only extracts & explains with cited rule IDs; low confidence forces human handover |
| **PDPA / Sensitive PII sent to external Gemini AI Studio API** | Personal data exposure | Redact/tokenize NIC and contact details before prompt calls where full text isn't required; use paid/zero-retention API tier or local LiteLLM model for PII-heavy extraction; enforce Drive/DB encryption & retention schedules |
| **Duplicate execution on agent crash or retry** | Duplicate fees, emails, or transitions | Every `PoolJob`, `AgentAction`, `Notification`, and state transition uses deterministic `idempotency_key` + PostgreSQL unique constraints + transactional outbox |
| **External agency has no API** | Cases stall at `AWAITING_CLEARANCES` | First-class manual fallback via Gmail PDF packet + scheduled chase reminders + officer upload screen |
