# Data Model & Schema: Sri Lanka House Building Permit & CoC System

**Feature**: `001-sl-house-permit-system` | **Date**: 2026-12-08

## 1. Entity-Relationship Overview

```mermaid
erDiagram
    Authority ||--o{ RuleSet : "versions"
    Authority ||--o{ Case : "governs"
    Applicant ||--o{ Case : "submits"
    LandParcel ||--o{ Case : "subject_of"
    RuleSet ||--o{ Case : "pinned_to"
    Case ||--o{ Document : "contains"
    Case ||--o{ Drawing : "includes"
    Case ||--o{ Clearance : "requires"
    Case ||--o{ Inspection : "undergoes"
    Case ||--o{ AgentAction : "logged_by"
    Case ||--o{ HumanDecision : "decided_by"
    Case ||--o| Permit : "yields"
    Case ||--o| Certificate : "yields_coc"
    Case ||--o{ Notification : "triggers"
    Case ||--o{ PoolJob : "dispatches"
    AgentAction }o--o| HumanDecision : "reviewed_by"
```

---

## 2. Canonical Entities (Minimum Required + Operational Tables)

### 2.1 `Authority` (Tenant / Institution Registry)
| Field | Type | Constraints / Notes |
|---|---|---|
| `id` | `UUID` | PK |
| `code` | `VARCHAR(32)` | Unique (e.g., `LA-CMB-MC`, `DS-THIM`, `UDA-WP`) |
| `name_en`, `name_si`, `name_ta` | `TEXT` | Trilingual institutional display names |
| `institution_type` | `ENUM` | `MUNICIPAL_COUNCIL \| URBAN_COUNCIL \| PRADESHIYA_SABHA \| DIVISIONAL_SECRETARIAT \| UDA \| CLEARANCE_AGENCY` |
| `drive_root_folder_id` | `TEXT` | Google Drive root folder for this institution |
| `active` | `BOOLEAN` | Default `true` |

### 2.2 `RuleSet` (Versioned, Per Local Authority)
| Field | Type | Constraints / Notes |
|---|---|---|
| `id` | `UUID` | PK |
| `authority_id` | `UUID` | FK -> `Authority.id` |
| `version` | `VARCHAR(32)` | SemVer/monotonic per authority (e.g., `2026.1.0`), Unique `(authority_id, version)` |
| `status` | `ENUM` | `DRAFT \| PUBLISHED \| RETIRED` |
| `effective_from` | `TIMESTAMPTZ` | Activation date |
| `source_sheet_id` | `TEXT` | Optional Google Sheets ID used for authoring |
| `config_json` | `JSONB` | Structured rules: `checklist_matrix`, `fee_formula`, `zoning_setbacks`, `height_coverage_limits`, `uda_escalation_thresholds`, `clearance_triggers`, `sla_timelines_days`, `confidence_thresholds`, `permit_validity_config`, `retention_policy` |
| `published_by` | `UUID` | FK -> `OfficerAccount.id` |
| `checksum_sha256` | `CHAR(64)` | Tamper-evidence hash of `config_json` |

### 2.3 `Applicant`
| Field | Type | Constraints / Notes |
|---|---|---|
| `id` | `UUID` | PK |
| `user_subject` | `TEXT` | OAuth2 subject ID (unique) |
| `full_name` | `TEXT` | PII — encrypted at rest / masked cross-institution |
| `nic_or_passport_hash` | `CHAR(64)` | Salted hash for duplicate/identity matching |
| `nic_masked` | `VARCHAR(16)` | Masked display e.g., `****1234V` (full NIC encrypted column `nic_encrypted`) |
| `email` | `TEXT` | Gmail notification target |
| `phone` | `VARCHAR(32)` | SMS/WhatsApp optional channel |
| `preferred_language` | `ENUM` | `si \| ta \| en` |
| `retention_purge_after` | `TIMESTAMPTZ` | Computed from `RuleSet.retention_policy` |

### 2.4 `LandParcel`
| Field | Type | Constraints / Notes |
|---|---|---|
| `id` | `UUID` | PK |
| `authority_id` | `UUID` | FK -> `Authority.id` (governing LA) |
| `ds_authority_id` | `UUID` | Nullable FK -> `Authority.id` (Divisional Secretariat if State land) |
| `type` | `ENUM` | **`private` \| `State permit` \| `State grant`** |
| `deed_or_instrument_no` | `TEXT` | Deed No. or LDO Permit/Grant No. |
| `survey_plan_no` | `TEXT` | Licensed Surveyor plan number & date |
| `lot_no` | `VARCHAR(64)` | Lot identifier |
| `extent_perches` | `NUMERIC(10,2)` | Land area in perches (or configured unit) |
| `assessment_no` | `TEXT` | Nullable municipal assessment / street address |
| `ward_or_zone` | `TEXT` | Zoning key matched against `RuleSet` |
| `geo_coordinates` | `JSONB` | Optional `{lat, lng}` |

### 2.5 `Case`
| Field | Type | Constraints / Notes |
|---|---|---|
| `id` | `UUID` | PK |
| `case_ref` | `VARCHAR(40)` | Unique human reference assigned on registration (e.g., `LA-2026-000142`), nullable in `DRAFT` |
| `authority_id` | `UUID` | FK -> `Authority.id` |
| `ruleset_id` | `UUID` | FK -> `RuleSet.id` (pinned at `SUBMITTED`) |
| `applicant_id` | `UUID` | FK -> `Applicant.id` |
| `land_parcel_id` | `UUID` | FK -> `LandParcel.id` |
| `state` | `ENUM` | `DRAFT \| SUBMITTED \| ENTITLEMENT_CHECK \| ENTITLEMENT_CONFIRMED \| REGISTERED \| UNDER_REVIEW \| AWAITING_CLEARANCES \| INSPECTION \| DECISION_PENDING \| APPROVED \| REJECTED \| ESCALATED_TO_UDA \| UDA_DECISION \| PERMIT_ISSUED \| CONSTRUCTION \| COC_REQUESTED \| COC_INSPECTION \| COC_ISSUED \| DEVIATIONS_FOUND \| INFO_REQUESTED \| PERMIT_EXPIRED \| RENEWAL_REQUESTED \| APPEAL` |
| `return_state` | `ENUM` | Nullable — stores state to resume after `INFO_REQUESTED` or `APPEAL` |
| `current_pool` | `ENUM` | `ORCHESTRATOR \| INTAKE \| DIVISIONAL_SECRETARIAT \| LA_PERMIT \| UDA_ESCALATION \| CONFORMITY \| HUMAN_GATE` |
| `direct_uda_enforcement` | `BOOLEAN` | True when configured large-development threshold routes directly to UDA Enforcement Division |
| `processing_fee_lkr` | `NUMERIC(12,2)` | Calculated from `RuleSet` at registration |
| `fee_paid` | `BOOLEAN` | Payment confirmation flag |
| `sla_due_at` | `TIMESTAMPTZ` | Current stage deadline |
| `drive_folder_id` | `TEXT` | Case Google Drive folder ID |
| `state_version` | `INTEGER` | Optimistic locking counter (`>= 1`) |
| `created_at`, `updated_at` | `TIMESTAMPTZ` | UTC timestamps |

### 2.6 `Document`
| Field | Type | Constraints / Notes |
|---|---|---|
| `id` | `UUID` | PK |
| `case_id` | `UUID` | FK -> `Case.id` |
| `doc_type` | `ENUM` | `APPLICATION_FORM \| SURVEY_PLAN \| DEED \| LDO_PERMIT \| LDO_GRANT \| APPLICANT_ID \| RATES_RECEIPT \| LOCATION_SKETCH \| DECLARATION \| PAYMENT_RECEIPT \| COMMITTEE_PAPER \| CLEARANCE_RESPONSE \| AS_BUILT_PHOTO \| OTHER` |
| `drive_file_id` | `TEXT` | Google Drive file ID |
| `docs_doc_id` | `TEXT` | Nullable Google Docs ID (for generated drafts) |
| `mime_type` | `VARCHAR(128)` | e.g., `application/pdf`, `image/jpeg` |
| `sha256` | `CHAR(64)` | Integrity digest at upload |
| `visibility_scope` | `ENUM` | `APPLICANT_AND_ALL_ASSIGNED \| DS_ONLY \| LA_AND_UDA \| PUBLIC_CERTIFICATE` |
| `verification_status` | `ENUM` | `PENDING \| VERIFIED \| TAMPER_SUSPECTED \| MISMATCH \| REJECTED` |
| `extracted_metadata` | `JSONB` | OCR/structured fields with confidence |
| `uploaded_by` | `UUID` | Actor ID |
| `created_at` | `TIMESTAMPTZ` | Upload timestamp |

### 2.7 `Drawing`
| Field | Type | Constraints / Notes |
|---|---|---|
| `id` | `UUID` | PK |
| `case_id` | `UUID` | FK -> `Case.id` |
| `drawing_kind` | `ENUM` | `ARCHITECTURAL \| STRUCTURAL \| SITE_PLAN \| AS_BUILT` |
| `version_no` | `INTEGER` | `1, 2, ...` |
| `drive_file_id` | `TEXT` | Google Drive file ID |
| `architect_reg_no` | `TEXT` | Chartered Architect registration reference |
| `architect_signed_at` | `TIMESTAMPTZ` | Mandatory before submission |
| `engineer_reg_no` | `TEXT` | Chartered Engineer registration reference (when required by `RuleSet`) |
| `engineer_signed_at` | `TIMESTAMPTZ` | Mandatory when structural signature required |
| `declared_metrics` | `JSONB` | `{floor_area_sqm, storeys, height_m, plot_coverage_pct, setbacks_m: {front, rear, left, right}}` |
| `agent_extracted_metrics` | `JSONB` | Metrics extracted by Plan Pre-Check / As-Built agents |
| `precheck_findings` | `JSONB` | List of rule evaluations & cited clauses |

### 2.8 `Clearance`
| Field | Type | Constraints / Notes |
|---|---|---|
| `id` | `UUID` | PK |
| `case_id` | `UUID` | FK -> `Case.id` |
| `agency_code` | `VARCHAR(32)` | e.g., `CEA`, `NBRO`, `RDA`, `CCD`, `FIRE`, `NWSDB` |
| `trigger_rule_id` | `TEXT` | `RuleSet` clause ID that required this clearance |
| `channel` | `ENUM` | `API \| MANUAL_EMAIL_FALLBACK` |
| `status` | `ENUM` | `REQUESTED \| CHASED \| APPROVED \| CONDITIONAL \| REJECTED \| WAIVED_BY_OFFICER` |
| `chase_count` | `INTEGER` | Number of SLA reminders sent |
| `last_chased_at` | `TIMESTAMPTZ` | Timestamp of last reminder |
| `response_document_id` | `UUID` | Nullable FK -> `Document.id` |
| `conditions_text` | `TEXT` | Agency conditions passed into Permit/Decision draft |
| `due_at` | `TIMESTAMPTZ` | Configured SLA deadline |

### 2.9 `Inspection`
| Field | Type | Constraints / Notes |
|---|---|---|
| `id` | `UUID` | PK |
| `case_id` | `UUID` | FK -> `Case.id` |
| `inspection_type` | `ENUM` | `PRE_PERMIT_SITE \| COC_FINAL` |
| `officer_id` | `UUID` | FK -> `OfficerAccount.id` (Technical Officer or CoC Inspector) |
| `calendar_event_id` | `TEXT` | Google Calendar event ID |
| `scheduled_start`, `scheduled_end` | `TIMESTAMPTZ` | Scheduled window |
| `checklist_template` | `JSONB` | Prepared by Inspection Agent from `RuleSet` + drawings |
| `officer_findings` | `JSONB` | Recorded measurements, photo document IDs, pass/deviations |
| `outcome` | `ENUM` | `SCHEDULED \| PASSED \| ISSUES_FOUND \| DEVIATIONS_FOUND \| CANCELLED` |
| `completed_at` | `TIMESTAMPTZ` | Timestamp of field sign-off |

### 2.10 `AgentAction` *(Immutable Append-Only)*
| Field | Type | Constraints / Notes |
|---|---|---|
| `id` | `UUID` | PK |
| `case_id` | `UUID` | FK -> `Case.id` |
| `idempotency_key` | `VARCHAR(128)` | Unique — prevents duplicate executions |
| `pool` | `ENUM` | `INTAKE \| DIVISIONAL_SECRETARIAT \| LA_PERMIT \| UDA_ESCALATION \| CONFORMITY \| ORCHESTRATOR` |
| `agent_name` | `VARCHAR(64)` | e.g., `regulation_agent`, `entitlement_agent` |
| `agent_version` | `VARCHAR(32)` | Prompt/code version |
| `model_id` | `VARCHAR(64)` | e.g., `gemini-2.5-flash` (non-Vertex) |
| `ruleset_id` | `UUID` | FK -> `RuleSet.id` |
| `inputs_json` | `JSONB` | Sanitized structured inputs |
| `outputs_json` | `JSONB` | Structured output, recommendation, findings |
| `citations` | `JSONB` | Array of `{rule_id, rule_clause, document_id, page_or_section}` |
| `confidence_score` | `NUMERIC(4,3)` | `0.000` to `1.000` |
| `handover_triggered` | `BOOLEAN` | True if confidence < threshold or trigger fired |
| `handover_reason` | `TEXT` | Nullable reason code |
| `created_at` | `TIMESTAMPTZ` | Immutable timestamp |

### 2.11 `HumanDecision` *(Immutable Append-Only)*
| Field | Type | Constraints / Notes |
|---|---|---|
| `id` | `UUID` | PK |
| `case_id` | `UUID` | FK -> `Case.id` |
| `gate_name` | `ENUM` | `APPLICANT_SUBMIT \| PROFESSIONAL_SIGN \| DS_ENTITLEMENT \| LA_SITE_INSPECTION \| LA_AUTHORISED_DECISION \| UDA_COMMITTEE_DECISION \| COC_INSPECTION \| APPEAL_DECISION \| RENEWAL_DECISION` |
| `officer_id` | `UUID` | FK -> `OfficerAccount.id` (or Applicant/Professional ID at intake gate) |
| `officer_name_snapshot` | `TEXT` | Named officer at decision time |
| `officer_role_snapshot` | `TEXT` | Statutory role title |
| `referenced_agent_action_id` | `UUID` | Nullable FK -> `AgentAction.id` |
| `agent_recommendation` | `TEXT` | Snapshot of agent recommendation |
| `decision` | `ENUM` | `CONFIRM \| APPROVE \| REJECT \| ESCALATE \| REQUEST_INFO \| CONFIRM_ENTITLEMENT \| REFUSE_ENTITLEMENT \| PASS_INSPECTION \| FAIL_INSPECTION \| ISSUE_COC \| REFUSE_COC` |
| `departed_from_recommendation` | `BOOLEAN` | Computed/verified against `agent_recommendation` |
| `rationale` | `TEXT` | **CHECK constraint**: `NOT departed_from_recommendation OR length(trim(rationale)) >= 10` |
| `cited_rules` | `JSONB` | Rule IDs relied upon |
| `signature_attestation` | `JSONB` | `{auth_provider, token_jti, signed_at, ip_hash}` |
| `created_at` | `TIMESTAMPTZ` | Immutable timestamp |

### 2.12 `Permit`
| Field | Type | Constraints / Notes |
|---|---|---|
| `id` | `UUID` | PK |
| `case_id` | `UUID` | Unique FK -> `Case.id` |
| `permit_no` | `VARCHAR(48)` | Unique statutory permit reference |
| `issued_by_decision_id` | `UUID` | FK -> `HumanDecision.id` |
| `conditions` | `JSONB` | Combined LA + Clearance + UDA conditions |
| `issued_at` | `TIMESTAMPTZ` | Issuance date |
| `valid_until` | `TIMESTAMPTZ` | Base validity (configured, e.g., 1 year per prompt) |
| `extension_years_used` | `NUMERIC(3,1)` | Tracks extensions up to configured max (e.g., 2 years) |
| `work_started_verified` | `BOOLEAN` | Required for extension |
| `status` | `ENUM` | `ACTIVE \| RENEWAL_REQUESTED \| EXPIRED \| SUPERSEDED_BY_COC \| REVOKED` |
| `signed_pdf_drive_id` | `TEXT` | Google Drive signed permit PDF |

### 2.13 `Certificate` (Certificate of Conformity)
| Field | Type | Constraints / Notes |
|---|---|---|
| `id` | `UUID` | PK |
| `case_id` | `UUID` | Unique FK -> `Case.id` |
| `coc_no` | `VARCHAR(48)` | Unique CoC number (nullable if `REFUSED` with deviations) |
| `inspection_id` | `UUID` | FK -> `Inspection.id` |
| `issued_by_decision_id` | `UUID` | FK -> `HumanDecision.id` |
| `status` | `ENUM` | `DRAFT \| ISSUED \| REFUSED_DEVIATIONS` |
| `deviations` | `JSONB` | List of `{clause, expected, observed, severity}` |
| `issued_at` | `TIMESTAMPTZ` | Nullable until signed |
| `signed_pdf_drive_id` | `TEXT` | Google Drive signed CoC PDF |

### 2.14 `Notification` & `PoolJob` (Resilience & Trilingual Messaging)
- **`Notification`**: `id`, `case_id`, `recipient_type`, `recipient_address`, `channel` (`GMAIL | PORTAL | SMS`), `language` (`si | ta | en`), `template_key`, `subject`, `body_rendered`, `status` (`QUEUED | SENT | FAILED`), `gmail_message_id`, `idempotency_key` (unique), `sent_at`.
- **`PoolJob`** (Transactional Outbox + Queue Record): `id`, `case_id`, `target_pool`, `task_type`, `idempotency_key` (unique), `payload_json`, `status` (`PENDING | DISPATCHED | COMPLETED | FAILED_DLQ`), `attempts`, `next_retry_at`, `created_at`.

---

## 3. Data Protection & Retention Policy Fields
- `Applicant.nic_encrypted` and `phone` are stored encrypted using envelope encryption and masked (`****1234V`) in non-owner views.
- `Document.visibility_scope` is enforced at API & Drive-proxy layer: officers never receive raw Google Drive links bypassing RBAC; downloads stream through the RBAC-checked API or scoped temporary grants.
- Retention sweeper job evaluates `RuleSet.retention_policy` (`active_case_retention_years`, `rejected_case_anonymize_after_days`, `audit_log_immutable_years`) to anonymize personal fields while preserving immutable statutory audit trails (`AgentAction`, `HumanDecision` hashes).
