// OCR autofill rules for the Building Application form (pure, unit-tested).
//
// A document upload (NIC scan, deed, survey plan) is read by the OCR model. For every form field it can
// feed we decide one of:
//   auto     - confident reading, field was empty  -> filled, marked "please verify"
//   manual   - not read reliably / not present      -> left empty, highlighted "manual entry needed"
//   conflict - confident reading that differs from what the applicant already typed -> kept, flagged
// Values the applicant typed are never overwritten.
import type { OcrDocType, OcrResult } from '../api/types'
import type { Values } from './applicationForm'

export const OCR_CONFIDENCE_THRESHOLD = 0.8

export interface OcrSource {
  docType: OcrDocType
  /** OCR result key -> form field id */
  map: Record<string, string>
}

/** File field id -> what reading it can fill. */
export const OCR_SOURCES: Record<string, OcrSource> = {
  nicScan: { docType: 'NIC', map: { full_name: 'fullName', nic: 'nic', address: 'corrAddr' } },
  deed: {
    docType: 'DEED',
    map: { deed_no: 'deedNo', lot_no: 'lotNo', survey_plan_no: 'surveyNo', extent_perches: 'landSize', property_address: 'siteAddr' },
  },
  surveyPlan: {
    docType: 'SURVEY_PLAN',
    map: { survey_plan_no: 'surveyNo', lot_no: 'lotNo', extent_perches: 'landSize', surveyor_name: 'surveyor', survey_date: 'surveyDate', gn_division: 'gnDiv' },
  },
}

export type OcrFlagStatus = 'auto' | 'manual' | 'conflict'
export interface OcrFlag {
  status: OcrFlagStatus
  /** The file field whose reading produced this flag. */
  from: string
  docType: OcrDocType
  /** auto: the filled value; manual: the model's low-confidence guess (if any); conflict: what the document shows. */
  value?: string
  confidence?: number
}

export type OcrPhase = 'reading' | 'done' | 'failed' | 'unsupported'
export interface OcrStatus {
  phase: OcrPhase
  filled?: number
}

const MIME_BY_EXT: Record<string, string> = { pdf: 'application/pdf', png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp' }
const SUPPORTED = new Set(Object.values(MIME_BY_EXT))

/** MIME type to send to the OCR endpoint, or null when the file type can't be read (e.g. DWG, DOCX). */
export function ocrMime(file: { name: string; type: string }): string | null {
  if (SUPPORTED.has(file.type)) return file.type
  const ext = file.name.split('.').pop()?.toLowerCase() ?? ''
  return MIME_BY_EXT[ext] ?? null
}

const norm = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '')

export interface OcrOutcome {
  fills: Record<string, string>
  flags: Record<string, OcrFlag>
}

export function applyOcr(fileId: string, result: OcrResult, values: Values, threshold = OCR_CONFIDENCE_THRESHOLD): OcrOutcome {
  const src = OCR_SOURCES[fileId]
  const fills: Record<string, string> = {}
  const flags: Record<string, OcrFlag> = {}
  if (!src) return { fills, flags }
  for (const [key, fieldId] of Object.entries(src.map)) {
    const r = result.fields[key]
    const read = r?.value?.trim() || null
    const current = (values[fieldId] ?? '').trim()
    const base = { from: fileId, docType: src.docType }
    const sure = !!read && r.confidence >= threshold
    if (current) {
      if (sure && norm(read) !== norm(current)) flags[fieldId] = { ...base, status: 'conflict', value: read, confidence: r.confidence }
      continue
    }
    if (sure) {
      fills[fieldId] = read
      flags[fieldId] = { ...base, status: 'auto', value: read, confidence: r.confidence }
    } else {
      flags[fieldId] = { ...base, status: 'manual', value: read ?? undefined, confidence: r?.confidence }
    }
  }
  return { fills, flags }
}

/** OCR failed or the file can't be read: every still-empty field this document feeds needs manual entry. */
export function failureFlags(fileId: string, values: Values): Record<string, OcrFlag> {
  const src = OCR_SOURCES[fileId]
  const flags: Record<string, OcrFlag> = {}
  if (!src) return flags
  for (const fieldId of Object.values(src.map)) {
    if (!(values[fieldId] ?? '').trim()) flags[fieldId] = { status: 'manual', from: fileId, docType: src.docType }
  }
  return flags
}

export function dropFlagsFrom(flags: Record<string, OcrFlag>, fileId: string): Record<string, OcrFlag> {
  return Object.fromEntries(Object.entries(flags).filter(([, f]) => f.from !== fileId))
}
