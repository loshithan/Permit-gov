import { api, fileToBase64 } from './client'
import type {
  Authority,
  CaseDetail,
  CaseDocument,
  CaseSummary,
  DocumentReview,
  ChecklistResponse,
  CreateCaseRequest,
  DrawingUpload,
  HandoverPackage,
  HumanDecisionResponse,
  HumanSubmitGateRequest,
  InspectionFindingsRequest,
  Lang,
  ManualClearanceResponseRequest,
  Me,
  OcrDocType,
  OcrResult,
  PoolJobReceipt,
  RecordHumanDecisionRequest,
  RuleSetSyncResult,
  RuleSetVersion,
  ClearancePortalView,
} from './types'

export const endpoints = {
  me: () => api.get<Me>('/me'),
  authorities: () => api.get<Authority[]>('/authorities'),
  cases: () => api.get<CaseSummary[]>('/cases'),
  createCase: (req: CreateCaseRequest) => api.post<CaseSummary>('/cases', req),
  caseDetail: (id: string) => api.get<CaseDetail>(`/cases/${id}`),
  checklist: (id: string, lang: Lang) =>
    api.get<ChecklistResponse>(`/cases/${id}/checklist?lang=${lang}`),
  uploadDocument: async (caseId: string, docType: string, file: File) =>
    api.post<CaseDocument>(`/cases/${caseId}/documents`, {
      doc_type: docType,
      filename: file.name,
      mime_type: file.type || 'application/octet-stream',
      content_base64: await fileToBase64(file),
    }),
  uploadDrawing: async (
    caseId: string,
    file: File,
    meta: Omit<DrawingUpload, 'filename' | 'content_base64'>,
  ) =>
    api.post<unknown>(`/cases/${caseId}/drawings`, {
      ...meta,
      filename: file.name,
      content_base64: await fileToBase64(file),
    }),
  /** Stateless: read form fields off a NIC / deed / survey plan so the portal can auto-fill them. */
  ocrExtract: async (docType: OcrDocType, file: File, mimeType: string) =>
    api.post<OcrResult>('/ocr/extract', {
      doc_type: docType,
      filename: file.name,
      mime_type: mimeType,
      content_base64: await fileToBase64(file),
    }),
  runPrecheck: (caseId: string, idempotency_key: string) =>
    api.post<PoolJobReceipt>(`/cases/${caseId}/intake/run-precheck`, { idempotency_key }),
  submit: (caseId: string, req: HumanSubmitGateRequest) =>
    api.post<CaseSummary>(`/cases/${caseId}/submit`, req),
  documentReview: (caseId: string) => api.get<DocumentReview>(`/cases/${caseId}/document-review`),
  handover: (caseId: string) => api.get<HandoverPackage>(`/cases/${caseId}/handover`),
  decide: (caseId: string, req: RecordHumanDecisionRequest) =>
    api.post<HumanDecisionResponse>(`/cases/${caseId}/decisions`, req),
  manualClearance: (caseId: string, clearanceId: string, req: ManualClearanceResponseRequest) =>
    api.post<unknown>(`/cases/${caseId}/clearances/${clearanceId}/manual-response`, req),
  findings: (caseId: string, inspectionId: string, req: InspectionFindingsRequest) =>
    api.post<unknown>(`/cases/${caseId}/inspections/${inspectionId}/findings`, req),
  infoResponse: (caseId: string, body: { message: string; document_ids: string[]; idempotency_key: string }) =>
    api.post<unknown>(`/cases/${caseId}/info-response`, body),
  startConstruction: (caseId: string, idempotency_key: string) =>
    api.post<unknown>(`/cases/${caseId}/start-construction`, { idempotency_key }),
  cocRequest: (
    caseId: string,
    body: { as_built_document_ids: string[]; declaration_signed: true; idempotency_key: string },
  ) => api.post<unknown>(`/cases/${caseId}/coc-request`, body),
  renewalRequest: (
    caseId: string,
    body: {
      requested_extension_months: number
      work_started_evidence_doc_ids: string[]
      idempotency_key: string
    },
  ) => api.post<unknown>(`/cases/${caseId}/renewal-request`, body),
  appeal: (caseId: string, body: { grounds: string; idempotency_key: string }) =>
    api.post<unknown>(`/cases/${caseId}/appeal`, body),
  clearancePortalGet: (token: string) =>
    api.get<ClearancePortalView>(`/clearance-portal/${encodeURIComponent(token)}`, { auth: false }),
  clearancePortalRespond: (
    token: string,
    body: { status: string; conditions_text: string; response_filename: string; content_base64: string },
  ) => api.post<unknown>(`/clearance-portal/${encodeURIComponent(token)}/response`, body, { auth: false }),
  rulesets: (authorityId: string) =>
    api.get<RuleSetVersion[]>(`/admin/rulesets?authority_id=${encodeURIComponent(authorityId)}`),
  syncRuleset: (authority_id: string, sheet_id: string) =>
    api.post<RuleSetSyncResult>('/admin/rulesets/sync', { authority_id, sheet_id }),
  publishRuleset: (id: string) => api.post<RuleSetVersion>(`/admin/rulesets/${id}/publish`),
}
