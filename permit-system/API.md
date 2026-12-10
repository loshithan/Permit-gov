# REST API used by the frontend (base `/api/v1`, dev server on :8000)

Auth: `Authorization: Bearer dev:<email>` (AUTH_MODE=dev). Seeded dev users:
applicant@example.lk (APPLICANT), architect@example.lk (APPLICANT), ds.officer@example.lk (DS_LAND_OFFICER),
la.tech@example.lk (LA_TECHNICAL_OFFICER), la.auth@example.lk (LA_AUTHORISED_OFFICER), uda.director@example.lk (UDA_DIRECTOR),
coc.inspector@example.lk (COC_INSPECTOR), la.admin@example.lk (LA_RULESET_ADMIN).
Real mode: `Bearer <Google ID token>`. `GET /me` -> `{id,email,name,role,authority_id,institution_type}`.

Errors: JSON `{detail: string | {code, message}}`; 403 cross-institution, 409 stale `expected_state_version`, 422 validation / missing rationale.

| Method & path | Purpose |
|---|---|
| GET /me | current user |
| GET /authorities | list authorities |
| GET /cases | cases visible to the caller (role-scoped summaries) |
| POST /cases | CreateCaseRequest -> CaseSummary |
| GET /cases/{id} | CaseDetail: summary + timeline (HumanDecision/AgentAction digests), documents, clearances, inspections, permit, certificate |
| GET /cases/{id}/checklist?lang=si\|ta\|en | localized checklist `{items:[{doc_type,mandatory,description}], fee_note, ruleset_version}` |
| POST /cases/{id}/documents | `{doc_type, filename, mime_type, content_base64}` -> Document |
| POST /cases/{id}/drawings | `{drawing_kind, filename, content_base64, architect_reg_no, architect_signed, engineer_reg_no?, engineer_signed?, declared_metrics}` |
| POST /cases/{id}/intake/run-precheck | `{idempotency_key}` -> 202 PoolJobReceipt |
| POST /cases/{id}/submit | HumanSubmitGateRequest -> CaseSummary |
| GET /cases/{id}/handover | HumanHandoverPackage (role-scoped) |
| POST /cases/{id}/decisions | RecordHumanDecisionRequest -> HumanDecisionResponse (422 if departure without rationale >=10 chars) |
| POST /cases/{id}/clearances/{cid}/manual-response | ManualClearanceResponseRequest |
| POST /cases/{id}/inspections/{iid}/findings | InspectionFindingsRequest |
| POST /cases/{id}/info-response | `{message, document_ids[], idempotency_key}` resumes from INFO_REQUESTED |
| POST /cases/{id}/start-construction | `{idempotency_key}` |
| POST /cases/{id}/coc-request | CocRequestPayload |
| POST /cases/{id}/renewal-request | RenewalRequestPayload |
| POST /cases/{id}/appeal | `{grounds, idempotency_key}` |
| GET /clearance-portal/{token} | external agency view (scoped extracts only) |
| POST /clearance-portal/{token}/response | `{status, conditions_text, response_filename, content_base64}` |
| GET /admin/rulesets?authority_id= | list RuleSet versions |
| POST /admin/rulesets/sync | `{authority_id, sheet_id}` -> `{draft_ruleset_id, diff, validation_errors[], to_confirm[]}` |
| POST /admin/rulesets/{id}/publish | publish immutable version |

Case states, decisions, doc types, etc. are exactly those in specs/001-sl-house-permit-system/data-model.md and contracts/orchestrator-pools.openapi.yaml.
Handover options are returned in `available_options`; the UI must render them and require a rationale (>=10 chars) when the chosen option differs from `agent_recommendation`.
