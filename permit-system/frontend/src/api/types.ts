// Types mirror contracts/orchestrator-pools.openapi.yaml and permit-system/API.md.
// Response shapes the contract leaves open (CaseDetail, timeline, ...) are typed loosely and read defensively.

export type Lang = 'si' | 'ta' | 'en'

export type Role =
  | 'APPLICANT'
  | 'DS_LAND_OFFICER'
  | 'LA_TECHNICAL_OFFICER'
  | 'LA_AUTHORISED_OFFICER'
  | 'UDA_DIRECTOR'
  | 'COC_INSPECTOR'
  | 'LA_RULESET_ADMIN'

export interface Me {
  id: string
  email: string
  name: string
  role: Role
  authority_id: string | null
  institution_type: string | null
}

export interface Authority {
  id: string
  code: string
  name_en?: string
  name_si?: string
  name_ta?: string
  institution_type: string
}

export type LandType = 'private' | 'State permit' | 'State grant'

export interface CreateCaseRequest {
  authority_id: string
  preferred_language: Lang
  /** Optional applicant profile stored on the applicant record (NIC/phone are encrypted server-side). */
  applicant?: { full_name?: string; nic?: string; phone?: string }
  land_parcel: {
    type: LandType
    ds_authority_id?: string | null
    deed_or_instrument_no: string
    survey_plan_no: string
    lot_no?: string
    extent_perches: number
    ward_or_zone?: string
  }
}

export interface CaseSummary {
  id: string
  case_ref?: string | null
  state: string
  current_pool?: string
  ruleset_version?: string
  state_version: number
  authority_id?: string
  updated_at?: string
  created_at?: string
}

export interface TimelineEntry {
  id?: string
  kind?: string // HUMAN_DECISION | AGENT_ACTION
  agent?: string
  officer?: string
  gate?: string
  state_after?: string | null
  confidence?: number
  type?: string
  at?: string
  created_at?: string
  actor?: string
  actor_name?: string
  officer_name?: string
  agent_name?: string
  gate_name?: string
  decision?: string
  state?: string
  to_state?: string
  summary?: string
  recommendation?: string
  rationale?: string | null
  confidence_score?: number | null
  departed_from_recommendation?: boolean
}

export interface CaseDocument {
  id: string
  doc_type: string
  filename?: string
  mime_type?: string
  verification_status?: string
  created_at?: string
}

export interface ClearanceItem {
  id: string
  agency_code: string
  status: string
  channel?: string
  conditions_text?: string | null
  due_at?: string | null
}

export interface InspectionItem {
  id: string
  inspection_type: string
  outcome: string
  scheduled_start?: string | null
  scheduled_end?: string | null
  checklist_template?: unknown
  officer_findings?: unknown
}

export interface PermitInfo {
  permit_no?: string
  status?: string
  issued_at?: string
  valid_until?: string | null
  conditions?: unknown
}

export interface CertificateInfo {
  coc_no?: string | null
  status?: string
  issued_at?: string | null
  deviations?: Deviation[]
}

export interface CaseDetail extends CaseSummary {
  timeline?: TimelineEntry[]
  documents?: CaseDocument[]
  clearances?: ClearanceItem[]
  inspections?: InspectionItem[]
  permit?: PermitInfo | null
  certificate?: CertificateInfo | null
  fee_amount?: number | null
  /** Decimal string from the API (e.g. "2000.00") - never a float. */
  processing_fee_lkr?: string | number | null
  halted?: boolean
  land_type?: string
  parcel?: { type?: string; ward_or_zone?: string; survey_plan_no?: string; [k: string]: unknown }
  applicant?: { name?: string; nic_masked?: string; [k: string]: unknown }
  fee_paid?: boolean
  info_request_message?: string | null
  land_parcel?: { type?: string; deed_or_instrument_no?: string; survey_plan_no?: string; extent_perches?: number }
}

export interface ChecklistItem {
  doc_type: string
  mandatory: boolean
  description: string
}

export interface ChecklistResponse {
  items: ChecklistItem[]
  fee_note?: string | null
  ruleset_version?: string
}

export interface DocumentUpload {
  doc_type: string
  filename: string
  mime_type: string
  content_base64: string
}

export interface DrawingUpload {
  drawing_kind: string
  filename: string
  content_base64: string
  architect_reg_no: string
  architect_signed: boolean
  engineer_reg_no?: string | null
  engineer_signed?: boolean
  declared_metrics: Record<string, unknown>
}

export interface PoolJobReceipt {
  job_id: string
  target_pool?: string
  status?: string
}

export interface HumanSubmitGateRequest {
  applicant_confirmed: true
  architect_reg_no: string
  architect_signed: true
  engineer_reg_no?: string | null
  engineer_signed?: boolean
  idempotency_key: string
}

export type RuleStatus = 'PASS' | 'FAIL' | 'CONFLICT' | 'MISSING' | 'INFO'

export interface HandoverPackage {
  case_id: string
  case_ref?: string | null
  state: string
  gate_name: string
  ruleset_version?: string
  summary: string
  evidence: { document_id?: string; doc_type?: string; excerpt_or_finding?: string }[]
  cited_rules: { rule_id: string; clause?: string; status?: RuleStatus }[]
  agent_recommendation: string
  confidence_score: number
  handover_reasons: string[]
  available_options: string[]
}

export type DecisionCode =
  | 'CONFIRM_ENTITLEMENT'
  | 'REFUSE_ENTITLEMENT'
  | 'APPROVE'
  | 'REJECT'
  | 'ESCALATE'
  | 'REQUEST_INFO'
  | 'ISSUE_COC'
  | 'REFUSE_COC'
  | 'APPROVE_RENEWAL'
  | 'REJECT_RENEWAL'

export interface RecordHumanDecisionRequest {
  gate_name: string
  decision: DecisionCode | string
  referenced_agent_action_id?: string | null
  rationale?: string
  cited_rules?: string[]
  conditions?: string[]
  expected_state_version: number
  idempotency_key: string
}

export interface HumanDecisionResponse {
  decision_id: string
  new_state: string
  departed_from_recommendation: boolean
  permit_no?: string | null
  coc_no?: string | null
}

export interface ManualClearanceResponseRequest {
  status: 'APPROVED' | 'CONDITIONAL' | 'REJECTED'
  response_document_id: string
  conditions_text?: string | null
  recorded_by_notes: string
}

export interface Deviation {
  clause: string
  expected: string
  observed: string
  severity: 'MINOR' | 'MAJOR'
}

export interface InspectionFindingsRequest {
  outcome: 'PASSED' | 'ISSUES_FOUND' | 'DEVIATIONS_FOUND'
  checklist_results: Record<string, unknown>
  photo_document_ids: string[]
  deviations?: Deviation[]
  /** Technical Officer's confirm / override of the document & regulation review answers. */
  question_reviews?: QuestionReview[]
  notes: string
  idempotency_key: string
}

export interface RuleSetVersion {
  id: string
  authority_id?: string
  version: string
  status: 'DRAFT' | 'PUBLISHED' | 'RETIRED' | string
  effective_from?: string | null
  source_sheet_id?: string | null
  checksum_sha256?: string | null
}

export interface RuleSetSyncResult {
  draft_ruleset_id: string
  diff: unknown
  validation_errors: unknown[]
  to_confirm: unknown[]
}

export interface ClearancePortalView {
  agency_code?: string
  case_ref?: string | null
  summary?: string
  documents?: { id?: string; doc_type?: string; filename?: string }[]
  status?: string
  [k: string]: unknown
}

// ---- OCR assistance for the application form (POST /ocr/extract) ----
export type OcrDocType = 'NIC' | 'DEED' | 'SURVEY_PLAN'

export interface OcrFieldResult {
  value: string | null
  /** 0..1 - how sure the model is that it read the value exactly right. */
  confidence: number
}

export interface OcrResult {
  doc_type: OcrDocType
  model_id: string
  legibility: number
  fields: Record<string, OcrFieldResult>
}

// ---- Technical Officer document & regulation review (GET /cases/{id}/document-review) ----
export type ReviewStatus = 'PASS' | 'FAIL' | 'NEEDS_OFFICER'

export interface ReviewDocEvidence {
  document_id: string
  doc_type: string
  excerpt?: string | null
  page?: number | null
}

export interface ReviewRuleEvidence {
  rule_id?: string | null
  clause?: string | null
  required_value?: unknown
  proposed_value?: unknown
  status?: string | null
}

export interface ReviewPassage {
  text?: string | null
  document_title?: string | null
  authority?: string | null
  section_number?: string | null
  section_title?: string | null
  page_number?: number | null
  page_end?: number | null
  source_url?: string | null
  version?: string | null
  verification_status?: string | null
  needs_review?: boolean | null
  relevance_score?: number | null
}

export interface ReviewRegulationEvidence {
  available: boolean
  /** NOT_CONFIGURED | UNAVAILABLE | NO_PASSAGES_INDEXED | null */
  reason?: string | null
  passages: ReviewPassage[]
  /** True unless at least one verified, non-flagged passage was found. */
  insufficient_evidence: boolean
}

export interface ReviewQuestion {
  question_id: string
  text: Record<string, string>
  check: string
  status: ReviewStatus
  reason: string
  answer?: string | null
  expected?: string | null
  confidence: number
  document_evidence: ReviewDocEvidence[]
  rule_evidence: ReviewRuleEvidence[]
  regulation_evidence?: ReviewRegulationEvidence | null
}

/** The officer's confirm (agrees) or override per question; an override needs a note of at least 10 characters. */
export interface QuestionReview {
  question_id: string
  agrees: boolean
  note: string
}

export interface DocumentReview {
  case_id: string
  generated_at?: string
  model_id?: string | null
  ruleset_version?: string | null
  /** "ruleset" when the authority published its own questions, "default" otherwise. */
  question_source?: string | null
  confidence?: number | null
  counts?: Partial<Record<ReviewStatus, number>>
  questions: ReviewQuestion[]
  officer_reviews: QuestionReview[]
}
