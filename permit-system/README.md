# Sri Lanka House Building Permit & CoC Case-Management System

Multi-agent case management for house development permits and Certificates of Conformity (CoC).
**Agents advise; only named human officers decide.** Every statutory decision is an immutable `HumanDecision`
(≥10-char rationale whenever an officer departs from the agent's recommendation or refuses).
All fees, setbacks, thresholds and SLAs live in a versioned, checksummed **RuleSet** per authority – nothing statutory is
hard-coded. Sample values are fixtures tagged `PLACEHOLDER_CONFIRM_WITH_INSTITUTION` and must be confirmed by each institution.

```
backend/    FastAPI orchestrator (state machine, outbox, RBAC) + 5 ADK pool supervisors + ARQ workers
frontend/   React 19 + Vite + Tailwind, trilingual (si / ta / en)
API.md      REST contract shared with the frontend (dev auth = "Bearer dev:<email>")
```

Specs: `../specs/001-sl-house-permit-system` (+ `002`–`005` sub-features) and `../.specify/memory/constitution.md`.
**No Vertex AI** at this phase: the backend refuses to boot if `GOOGLE_GENAI_USE_VERTEXAI` is not `FALSE` or `vertexai` is imported.

## Quick start (offline, no cloud accounts needed)

```bash
cd backend
uv sync
PYTHONUTF8=1 uv run pytest tests -q            # unit + contract + scenario tests (SQLite, mock Workspace, mock LLM)
uv run ruff check . && uv run mypy src

# run the API with a local DB, inline pool dispatch and seeded demo users
export DATABASE_URL=sqlite:///./dev.db AUTH_MODE=dev WORKSPACE_MODE=mock LLM_MODE=mock POOL_DISPATCH_MODE=inline
uv run alembic upgrade head && uv run python -m src.domain.seed_sample_ruleset
uv run uvicorn src.orchestrator.app:app --port 8000

cd ../frontend
pnpm install && pnpm dev                        # http://localhost:5173 (proxies /api -> :8000)
pnpm test                                       # vitest
pnpm exec playwright install chromium && pnpm test:e2e   # needs the API above running + one DECISION_PENDING case
```

Seeded dev users (`@example.lk`): `la.auth`, `la.tech`, `la.admin`, `ds.officer`, `uda.director`, `coc.inspector`,
`la2.auth`, `la2.tech`, `la2.admin`, `clearance.fire`; any other address signs in as an applicant. See `API.md`.

## Full stack (Docker)

```bash
cp .env.example .env
docker compose up --build        # postgres 16, redis 7, migrate+seed, backend, 5 pool workers, scheduler, frontend (:8080)
```

Each pool is an independent ARQ deployment reading only its own queue (`queue.intake|ds|la_permit|uda|coc`);
pools receive only a scoped case slice and report back through the HMAC-signed `/internal/pools/callbacks`.

## Going live (requires credentials / institutional input)

- `LLM_MODE=live` + `GOOGLE_API_KEY` (Gemini Developer API) or `LLM_PROVIDER=litellm`.
- `WORKSPACE_MODE=google` + OAuth client for Drive/Docs/Sheets/Gmail/Calendar; `AUTH_MODE=google` + `GOOGLE_CLIENT_ID`.
- Replace every `PLACEHOLDER_CONFIRM_WITH_INSTITUTION` RuleSet value via the RuleSet console (Sheets sync → diff → publish).
- Change `POOL_HMAC_SECRET`, `PII_ENCRYPTION_KEY`, `PII_HASH_SALT`.
