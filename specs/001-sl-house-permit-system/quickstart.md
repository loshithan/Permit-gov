# Quickstart & Scenario Validation Guide

**Feature**: `001-sl-house-permit-system` | **Spec**: [spec.md](file:///D:/Permit-gov/specs/001-sl-house-permit-system/spec.md) | **Plan**: [plan.md](file:///D:/Permit-gov/specs/001-sl-house-permit-system/plan.md)

## Prerequisites (Once Phase 1 Implementation Is Built Under `permit-system/`)
- Python 3.12+ with `uv` or `pip`, Node.js 20+ / `pnpm`
- Docker & Docker Compose (PostgreSQL 16 + Redis 7)
- Environment variables in `permit-system/.env`:
  - `GOOGLE_GENAI_USE_VERTEXAI=FALSE`
  - `GOOGLE_API_KEY=<ai-studio-key>` (for live Gemini Developer API; tests run offline with deterministic mock LLM/Workspace adapters)
  - `WORKSPACE_MODE=mock` (local dev/tests) or `WORKSPACE_MODE=google` (Drive/Docs/Sheets/Gmail/Calendar OAuth2)

## Planned Validation Commands
1. **Start infrastructure & services**:
   ```powershell
   cd permit-system
   docker compose up -d postgres redis
   ```
2. **Run database migrations & seed a sample configurable `RuleSet` (tagged `PLACEHOLDER_CONFIRM_WITH_INSTITUTION`)**:
   ```powershell
   uv run alembic upgrade head
   uv run python -m src.domain.seed_sample_ruleset
   ```
3. **Run unit, contract, and the 5 canonical end-to-end scenario tests**:
   ```powershell
   uv run pytest tests/unit tests/contract tests/scenarios -v
   ```
   Expected coverage:
   - `test_clean_approval_private_land` (TC-01)
   - `test_state_grant_entitlement_gate` (TC-02)
   - `test_uda_escalation_and_return` (TC-03)
   - `test_rejection_and_tamper_mismatch` (TC-04)
   - `test_coc_with_deviations_and_remediation` (TC-05)
   - `test_override_requires_rationale`, `test_low_confidence_handover`, `test_idempotent_pool_replay`, `test_rbac_institution_isolation`, `test_no_vertex_ai_enforced`
4. **Run frontend unit, trilingual (`si`/`ta`/`en`), and Playwright human-gate checks**:
   ```powershell
   cd permit-system/frontend
   pnpm test
   ```
