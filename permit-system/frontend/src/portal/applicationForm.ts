// "Building Application" form: schema, validation, fee estimate and the mapping onto the permit API.
// Pure TypeScript (no React) so the rules can be unit-tested.
import type { CreateCaseRequest, DrawingUpload, LandType } from '../api/types'

export type Values = Record<string, string> // checkbox: 'true' | ''
export type Files = Record<string, File[]>

export type FieldType =
  | 'text'
  | 'textarea'
  | 'number'
  | 'email'
  | 'tel'
  | 'date'
  | 'radio'
  | 'select'
  | 'file'
  | 'checkbox'
  | 'fee'
  | 'authority' // Local Authority picker (value = authority id)
  | 'dsAuthority' // Divisional Secretariat picker (value = authority id)
  | 'landType' // private | State permit | State grant

export type ErrorCode = 'required' | 'choose' | 'attach' | 'certify' | 'nic' | 'email' | 'phone' | 'number' | 'negative' | 'max'
export interface FieldError {
  code: ErrorCode
  max?: number
}

export interface Field {
  id: string
  label: string
  /** Sinhala label shown beneath the English one. */
  si?: string
  type: FieldType
  required?: boolean | ((v: Values) => boolean)
  options?: string[]
  show?: (v: Values) => boolean
  hint?: string
  check?: (value: string) => ErrorCode | null
  max?: number
  step?: string
  multiple?: boolean
  readOnly?: boolean
}

export interface Section {
  id: string
  n: string
  title: string
  si: string
  fields: Field[]
}

// ---------------------------------------------------------------- option lists
export const USES = [
  'Vacant/bare land',
  'Residential - apartment',
  'Residential - individual house',
  'Commercial',
  'Government office',
  'Other office',
  'Restaurants/hotels',
  'Industry & workshops',
  'Warehouses',
  'Other',
]
const RESIDENTIAL = ['Residential - apartment', 'Residential - individual house']
const YN = ['Yes', 'No']
export const BANK = 'Bank/counter payment'
export const LAND_TYPES: LandType[] = ['private', 'State permit', 'State grant']

// ---------------------------------------------------------------- conditions
const isState = (v: Values) => v.landType !== 'private' && v.landType !== ''
const isNotOwner = (v: Values) => v.isOwner === 'No'
const isBank = (v: Values) => v.payMethod === BANK
const isNonRes = (v: Values) => !!v.propUse && v.propUse !== 'Vacant/bare land' && !RESIDENTIAL.includes(v.propUse)
const hasEngineer = (v: Values) => !!v.seName?.trim()

// ---------------------------------------------------------------- validators
const NIC_RE = /^(\d{9}[VvXx]|\d{12})$/
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
const PHONE_RE = /^\+?[0-9\s-]{7,15}$/
export const checkNic = (x: string): ErrorCode | null => (NIC_RE.test(x) ? null : 'nic')
export const checkEmail = (x: string): ErrorCode | null => (EMAIL_RE.test(x) ? null : 'email')
export const checkPhone = (x: string): ErrorCode | null => (PHONE_RE.test(x) ? null : 'phone')

// ---------------------------------------------------------------- schema
export const SECTIONS: Section[] = [
  {
    id: 's1',
    n: '1',
    title: 'Proposed development',
    si: 'යෝජිත සංවර්ධනය',
    fields: [
      { id: 'devType', label: 'Type of development', si: 'සංවර්ධනයේ වර්ගය', type: 'radio', required: true, options: ['New construction', 'Re-construction', 'Amendment', 'Alteration', 'Addition'] },
      { id: 'prevPlan', label: 'Previously approved building plan', type: 'file', hint: 'Needed for Amendment, Alteration or Addition', show: (v) => ['Amendment', 'Alteration', 'Addition'].includes(v.devType) },
      { id: 'assessNo', label: 'Assessment number', type: 'text' },
      { id: 'authority', label: 'Local authority', si: 'පළාත් පාලන ආයතනය', type: 'authority', required: true },
      { id: 'gnDiv', label: 'GN division', type: 'text' },
      { id: 'zone', label: 'Zone / ward code', type: 'text', hint: 'Zoning code from your certificate of zoning, if known (e.g. RES-1)' },
      { id: 'roadName', label: 'Road name', si: 'මාර්ගයේ නම', type: 'text' },
      { id: 'siteAddr', label: 'Address of proposed site', si: 'යෝජිත ඉඩමේ ලිපිනය', type: 'textarea', required: true },
      { id: 'ownership', label: 'Ownership of land', si: 'ඉඩමේ අයිතිය', type: 'radio', required: true, options: ['Freehold', 'Lease', 'Other'] },
      { id: 'ownOther', label: 'Specify other ownership', type: 'text', show: (v) => v.ownership === 'Other' },
      { id: 'landType', label: 'Land type', si: 'ඉඩම් වර්ගය', type: 'landType', required: true, hint: 'Selects the processing route and the required documents' },
      { id: 'dsAuthority', label: 'Divisional Secretariat', si: 'ප්‍රාදේශීය ලේකම් කාර්යාලය', type: 'dsAuthority', required: true, show: isState },
      { id: 'deedNo', label: 'Deed / instrument number', type: 'text', required: isState },
      { id: 'deed', label: 'Deed / ownership certificate', type: 'file' },
      { id: 'curUse', label: 'Current use of land', type: 'select', required: true, options: USES },
      { id: 'curUseDesc', label: 'Describe current use', type: 'text' },
      { id: 'propUse', label: 'Proposed use of building', type: 'select', required: true, options: USES },
      { id: 'propUseDesc', label: 'Describe proposed use', type: 'text' },
      { id: 'rateClear', label: 'Rate clearance receipt available', type: 'radio', options: YN },
      { id: 'rateNo', label: 'Receipt number and date paid', type: 'text', show: (v) => v.rateClear === 'Yes' },
      { id: 'rateFile', label: 'Rate clearance receipt', type: 'file', show: (v) => v.rateClear === 'Yes' },
    ],
  },
  {
    id: 's2',
    n: '2',
    title: 'Applicant',
    si: 'අයදුම්කරු',
    fields: [
      { id: 'salut', label: 'Salutation', type: 'radio', options: ['Mr.', 'Mrs.', 'Miss.', 'Rev.'] },
      { id: 'fullName', label: 'Full name', si: 'සම්පූර්ණ නම', type: 'text', required: true },
      { id: 'nic', label: 'NIC number', si: 'ජාතික හැඳුනුම්පත් අංකය', type: 'text', required: true, hint: 'Old format: 9 digits + V/X · New format: 12 digits', check: checkNic },
      { id: 'nicScan', label: 'NIC scan', type: 'file' },
      { id: 'tel', label: 'Telephone', type: 'tel', check: checkPhone },
      { id: 'mobile', label: 'Mobile', si: 'ජංගම දුරකථනය', type: 'tel', required: true, check: checkPhone },
      { id: 'fax', label: 'Fax', type: 'text' },
      { id: 'email', label: 'Email', si: 'විද්‍යුත් තැපෑල', type: 'email', required: true, check: checkEmail },
      { id: 'corrAddr', label: 'Correspondence address', type: 'textarea', required: true },
      { id: 'applType', label: 'Applicant is a', type: 'radio', options: ['Individual', 'Company', 'Association'] },
      { id: 'vat', label: 'VAT registration number', type: 'text', hint: 'Company or association only', show: (v) => ['Company', 'Association'].includes(v.applType) },
      { id: 'applDecl', label: "Applicant's declaration", type: 'file' },
      { id: 'isOwner', label: 'Is the applicant the land owner?', type: 'radio', options: YN },
      { id: 'ownerDet', label: 'Land owner details', type: 'textarea', show: isNotOwner },
      { id: 'ownerDecl', label: "Owner's declaration", type: 'file', show: isNotOwner },
      { id: 'ownerNic', label: "Owner's NIC scan", type: 'file', show: isNotOwner },
    ],
  },
  {
    id: 's3',
    n: '3',
    title: 'Access to site',
    si: 'ඉඩමට ප්‍රවේශය',
    fields: [
      { id: 'locMap', label: 'Location sketch / map', type: 'file', hint: 'Main town, junction, access road, landmarks' },
      { id: 'roadOwn', label: 'Ownership of access road', type: 'radio', options: ['Public', 'Private'] },
      { id: 'roadWidth', label: 'Width of road / access way (m)', type: 'number' },
    ],
  },
  {
    id: 's4',
    n: '4',
    title: 'Proposed site',
    si: 'යෝජිත ඉඩම',
    fields: [
      { id: 'landSize', label: 'Size of land (perches)', si: 'ඉඩමේ ප්‍රමාණය', type: 'number', required: true },
      { id: 'subdiv', label: 'Subdivision plan approved', type: 'radio', options: YN },
      { id: 'subdivRef', label: 'Subdivision plan reference number and date', type: 'text', show: (v) => v.subdiv === 'Yes' },
      { id: 'subdivFile', label: 'Approved subdivision plan', type: 'file', show: (v) => v.subdiv === 'Yes' },
      { id: 'surveyNo', label: 'Survey plan number', type: 'text', show: (v) => v.subdiv === 'No' },
      { id: 'surveyPlan', label: 'Survey plan', type: 'file', show: (v) => v.subdiv !== 'Yes' },
      { id: 'surveyor', label: 'Name of surveyor', type: 'text' },
      { id: 'surveyDate', label: 'Date of survey plan', type: 'date' },
      { id: 'lotNo', label: 'Lot number', type: 'text' },
      { id: 'frontage', label: 'Width of road frontage (m)', type: 'number' },
    ],
  },
  {
    id: 's5',
    n: '5',
    title: 'Boundary distances (metres)',
    si: 'මායිම් දුර',
    fields: [
      { id: 'bdFront', label: 'Front (m)', type: 'number' },
      { id: 'bdRear', label: 'Rear (m)', type: 'number' },
      { id: 'bdLeft', label: 'Left (m)', type: 'number' },
      { id: 'bdRight', label: 'Right (m)', type: 'number' },
    ],
  },
  {
    id: 's6',
    n: '6',
    title: 'Proposed development details',
    si: 'යෝජිත සංවර්ධන විස්තර',
    fields: [
      { id: 'floors', label: 'Number of floors', si: 'මහල් ගණන', type: 'number', required: true, step: '1' },
      { id: 'floorArea', label: 'Total floor area (sq.m)', si: 'මුළු බිම් ප්‍රමාණය', type: 'number', required: true },
      { id: 'height', label: 'Building height (m)', type: 'number' },
      { id: 'floorSched', label: 'Schedule of floor area', type: 'file', hint: 'Existing, proposed and total per floor' },
      { id: 'plotCov', label: 'Plot coverage (%)', type: 'number', max: 100, hint: 'Building footprint ÷ site area × 100' },
      { id: 'far', label: 'Floor area ratio', type: 'number', hint: 'Gross floor area ÷ site area' },
      { id: 'reclaimed', label: 'Is the site reclaimed or raised?', type: 'radio', options: YN },
      { id: 'reclaimFile', label: 'Reclamation or filling proposal', type: 'file', show: (v) => v.reclaimed === 'Yes' },
      { id: 'floorUse', label: 'Schedule of floor area by use per floor', type: 'file' },
      { id: 'plans', label: 'Plans of proposed development', type: 'file', required: true, multiple: true },
      { id: 'invest', label: 'Value of investment (LKR)', si: 'ආයෝජන වටිනාකම', type: 'number' },
      { id: 'aircon', label: 'Air conditioning type', type: 'radio', options: ['Central', 'Split', 'Not applicable'] },
      { id: 'materials', label: 'Construction materials', type: 'textarea' },
    ],
  },
  {
    id: 's7',
    n: '7 & 8',
    title: 'Non-residential and condominium details',
    si: 'නේවාසික නොවන සහ කොන්ඩොමීනියම් විස්තර',
    fields: [
      { id: 'parking', label: 'Parking and traffic impact', type: 'textarea', hint: 'Non-residential developments only', show: isNonRes },
      { id: 'elevators', label: 'Elevators provided', type: 'radio', options: YN },
      { id: 'generator', label: 'Standby generator provided', type: 'radio', options: YN },
      { id: 'transformer', label: 'Transformer provided', type: 'radio', options: YN },
    ],
  },
  {
    id: 's9',
    n: '9',
    title: 'Other arrangements',
    si: 'වෙනත් විධිවිධාන',
    fields: [
      { id: 'surfWater', label: 'Surface water drainage', type: 'textarea' },
      { id: 'sewage', label: 'Sewage disposal', type: 'textarea' },
      { id: 'wasteWater', label: 'Waste water disposal', type: 'textarea' },
      { id: 'solidWaste', label: 'Solid waste disposal', type: 'textarea' },
      { id: 'disabled', label: 'Facilities for disabled persons (Gazette 1467/15)', type: 'radio', options: YN },
      { id: 'rainHarvest', label: 'Rain water harvesting facilities', type: 'radio', options: YN },
    ],
  },
  {
    id: 's10',
    n: '10',
    title: 'Checklist of submitted documents',
    si: 'ලේඛන පිරික්සුම් ලැයිස්තුව',
    fields: [{ id: 'checklist', label: 'Checklist of submitted documents', type: 'file', multiple: true }],
  },
  {
    id: 's11',
    n: '11',
    title: 'Qualified person',
    si: 'සුදුසුකම් ලත් පුද්ගලයා',
    fields: [
      { id: 'qpName', label: 'Chartered architect / draftsman name', type: 'text', required: true },
      { id: 'qpReg', label: 'Registration number', type: 'text', required: true },
      { id: 'qpEmail', label: 'Qualified person email', type: 'email', check: checkEmail },
      { id: 'qpDecl', label: 'Qualified person declaration', type: 'file' },
      { id: 'qpSigned', label: 'The qualified person has signed the submitted plans', type: 'checkbox', required: true },
    ],
  },
  {
    id: 's12',
    n: '12',
    title: 'Structural engineer',
    si: 'ව්‍යුහාත්මක ඉංජිනේරු',
    fields: [
      { id: 'seName', label: 'Structural engineer name', type: 'text' },
      { id: 'seReg', label: 'Registration number', type: 'text', show: hasEngineer },
      { id: 'seEmail', label: 'Structural engineer email', type: 'email', check: checkEmail },
      { id: 'seDecl', label: 'Structural engineer declaration', type: 'file' },
      { id: 'seDrawing', label: 'Structural drawings', type: 'file', multiple: true, show: hasEngineer },
      { id: 'seSigned', label: 'The structural engineer has signed the drawings', type: 'checkbox', show: hasEngineer },
    ],
  },
  {
    id: 's13',
    n: '13',
    title: 'Clearances from other agencies',
    si: 'වෙනත් ආයතනවල අනුමැතීන්',
    fields: [{ id: 'clearances', label: 'Clearances already obtained from other agencies', type: 'textarea' }],
  },
  {
    id: 's14',
    n: '14',
    title: 'Additional uploads',
    si: 'අමතර ඇමුණුම්',
    fields: [
      { id: 'up1', label: 'Additional upload 1', type: 'file' },
      { id: 'up2', label: 'Additional upload 2', type: 'file' },
      { id: 'upDesc', label: 'Description of additional uploads', type: 'textarea' },
    ],
  },
  {
    id: 's15',
    n: '15',
    title: 'Application fee and payment',
    si: 'අයදුම්පත් ගාස්තුව සහ ගෙවීම',
    fields: [
      { id: 'appType', label: 'Application type', type: 'radio', options: ['Development permit', 'Preliminary planning clearance', 'Certificate of conformity', 'Change of use'] },
      { id: 'appSub', label: 'Sub-type (optional)', type: 'select', options: ['Sub-division', 'Parapet wall', 'Communication towers', 'Advertising boards', 'Residential building', 'Non-residential building'] },
      { id: 'distKm', label: 'Distance from nearest UDA office to site (km)', type: 'number' },
      { id: 'feeArea', label: 'Floor area (sq.m)', type: 'number', readOnly: true, hint: 'Filled automatically from Section 6' },
      { id: 'fee', label: 'Fee calculation', type: 'fee' },
      { id: 'payMethod', label: 'Payment method', type: 'radio', options: ['Pay online', BANK] },
      { id: 'slip', label: 'Pay slip', type: 'file', show: isBank },
      { id: 'paidAmt', label: 'Paid amount (LKR)', type: 'number', show: isBank },
      { id: 'paidDate', label: 'Paid date', type: 'date', show: isBank },
      { id: 'branch', label: 'Branch', type: 'text', show: isBank },
      { id: 'certify', label: 'I certify that all information furnished is true and accurate to the best of my knowledge.', type: 'checkbox', required: true },
    ],
  },
]

export const ALL_FIELDS: Field[] = SECTIONS.flatMap((s) => s.fields)
const FIELD_BY_ID: Record<string, Field> = Object.fromEntries(ALL_FIELDS.map((f) => [f.id, f]))

export function initialValues(): Values {
  const v: Values = {}
  for (const f of ALL_FIELDS) if (f.type !== 'file' && f.type !== 'fee') v[f.id] = ''
  v.landType = 'private'
  return v
}

// ---------------------------------------------------------------- visibility & validation
export const isVisible = (f: Field, v: Values) => (f.show ? f.show(v) : true)
export const isRequired = (f: Field, v: Values) => (typeof f.required === 'function' ? f.required(v) : !!f.required)

export function fieldError(f: Field, v: Values, files: Files): FieldError | null {
  if (f.type === 'fee') return null
  const required = isRequired(f, v)
  const value = (v[f.id] ?? '').trim()
  const empty = f.type === 'file' ? !(files[f.id]?.length) : value === ''
  if (empty) {
    if (!required) return null
    if (f.type === 'checkbox') return { code: 'certify' }
    if (f.type === 'file') return { code: 'attach' }
    if (f.type === 'radio' || f.type === 'select' || f.type === 'authority' || f.type === 'dsAuthority' || f.type === 'landType') return { code: 'choose' }
    return { code: 'required' }
  }
  if (f.type === 'number') {
    const n = Number(value)
    if (Number.isNaN(n)) return { code: 'number' }
    if (n < 0) return { code: 'negative' }
    if (f.max != null && n > f.max) return { code: 'max', max: f.max }
  }
  const code = f.check?.(value) ?? null
  return code ? { code } : null
}

/** Errors for every visible field; hidden fields are never validated. */
export function validate(v: Values, files: Files): Record<string, FieldError> {
  const errors: Record<string, FieldError> = {}
  for (const f of ALL_FIELDS) {
    if (!isVisible(f, v)) continue
    const e = fieldError(f, v, files)
    if (e) errors[f.id] = e
  }
  // Land extent must be positive for the permit API.
  if (!errors.landSize && !(Number(v.landSize) > 0)) errors.landSize = { code: 'required' }
  return errors
}

export function firstErrorId(errors: Record<string, FieldError>): string | null {
  return ALL_FIELDS.find((f) => errors[f.id])?.id ?? null
}

// ---------------------------------------------------------------- fee estimate
export interface FeeBreakdown {
  processing: number
  sscl: number
  vat: number
  transport: number
  total: number
}
const num = (s: string | undefined) => {
  const n = parseFloat(s ?? '')
  return Number.isNaN(n) ? 0 : n
}
export function computeFee(floorAreaSqm: number, km: number): FeeBreakdown {
  const processing = floorAreaSqm * 20
  const sscl = processing * 0.025
  const vat = (processing + sscl) * 0.18
  const transport = km * 100
  return { processing, sscl, vat, transport, total: processing + sscl + vat + transport }
}
export const feeFor = (v: Values) => computeFee(num(v.floorArea), num(v.distKm))

// ---------------------------------------------------------------- mapping onto the permit API
export function surveyPlanNo(v: Values): string {
  return (v.surveyNo?.trim() || v.subdivRef?.trim() || '')
}

export function buildCreateCaseRequest(v: Values, lang: CreateCaseRequest['preferred_language']): CreateCaseRequest {
  const landType = (v.landType || 'private') as LandType
  return {
    authority_id: v.authority,
    preferred_language: lang,
    applicant: {
      full_name: v.fullName.trim(),
      nic: v.nic.trim().toUpperCase(),
      phone: v.mobile.trim(),
    },
    land_parcel: {
      type: landType,
      ds_authority_id: landType !== 'private' ? v.dsAuthority : null,
      deed_or_instrument_no: v.deedNo.trim(),
      survey_plan_no: surveyPlanNo(v),
      lot_no: v.lotNo.trim() || undefined,
      extent_perches: Number(v.landSize),
      ward_or_zone: v.zone.trim() || undefined,
    },
  }
}

/** Which backend document type each uploaded form field is filed under. */
export function docTypeFor(fieldId: string, v: Values): string {
  switch (fieldId) {
    case 'deed':
      return v.landType === 'State permit' ? 'LDO_PERMIT' : v.landType === 'State grant' ? 'LDO_GRANT' : 'DEED'
    case 'nicScan':
      return 'APPLICANT_ID'
    case 'rateFile':
      return 'RATES_RECEIPT'
    case 'locMap':
      return 'LOCATION_SKETCH'
    case 'subdivFile':
    case 'surveyPlan':
      return 'SURVEY_PLAN'
    case 'applDecl':
      return 'DECLARATION'
    case 'slip':
      return 'PAYMENT_RECEIPT'
    default:
      return 'OTHER'
  }
}

const DRAWING_FIELDS: Record<string, string> = { plans: 'ARCHITECTURAL', seDrawing: 'STRUCTURAL' }

export interface UploadItem {
  key: string
  label: string
  file: File
  kind: 'document' | 'drawing'
  docType?: string
  drawingKind?: string
}

/** Every attached file of every visible field, in section order. */
export function buildUploadItems(v: Values, files: Files): UploadItem[] {
  const items: UploadItem[] = []
  for (const f of ALL_FIELDS) {
    if (f.type !== 'file' || !isVisible(f, v)) continue
    ;(files[f.id] ?? []).forEach((file, i) => {
      const base = { key: `${f.id}:${i}:${file.name}`, label: `${f.label}: ${file.name}`, file }
      const dk = DRAWING_FIELDS[f.id]
      items.push(dk ? { ...base, kind: 'drawing', drawingKind: dk } : { ...base, kind: 'document', docType: docTypeFor(f.id, v) })
    })
  }
  return items
}

const optNum = (s: string | undefined) => (s == null || s.trim() === '' ? null : Number(s))

export function buildDeclaredMetrics(v: Values): DrawingUpload['declared_metrics'] {
  return {
    floor_area_sqm: optNum(v.floorArea),
    storeys: optNum(v.floors),
    height_m: optNum(v.height),
    plot_coverage_pct: optNum(v.plotCov),
    setbacks_m: { front: optNum(v.bdFront), rear: optNum(v.bdRear), left: optNum(v.bdLeft), right: optNum(v.bdRight) },
  }
}

export function buildDrawingMeta(v: Values, kind: string): Omit<DrawingUpload, 'filename' | 'content_base64'> {
  return {
    drawing_kind: kind,
    architect_reg_no: v.qpReg.trim(),
    architect_signed: v.qpSigned === 'true',
    engineer_reg_no: hasEngineer(v) ? v.seReg?.trim() || null : null,
    engineer_signed: hasEngineer(v) && v.seSigned === 'true',
    declared_metrics: buildDeclaredMetrics(v),
  }
}

/** Machine-readable copy of the whole application, filed as the APPLICATION_FORM document. */
export function buildApplicationRecord(
  v: Values,
  files: Files,
  /** OCR provenance still on the form: which fields were read from which document, and which still needed manual entry. */
  ocr: Record<string, { status: string; docType: string; confidence?: number }> = {},
): Record<string, unknown> {
  const application: Record<string, Record<string, string>> = {}
  for (const s of SECTIONS) {
    const rows: Record<string, string> = {}
    for (const f of s.fields) {
      if (!isVisible(f, v) || f.type === 'file' || f.type === 'fee') continue
      const x = (v[f.id] ?? '').trim()
      if (x) rows[f.id] = x
    }
    application[s.n] = rows
  }
  const attachments: Record<string, string[]> = {}
  for (const f of ALL_FIELDS) if (f.type === 'file' && isVisible(f, v) && files[f.id]?.length) attachments[f.id] = files[f.id].map((x) => x.name)
  const ocrFields: Record<string, { status: string; document: string; confidence?: number }> = {}
  for (const [id, f] of Object.entries(ocr)) ocrFields[id] = { status: f.status, document: f.docType, confidence: f.confidence }
  return { form: 'building-application', version: 1, application, attachments, ocr: ocrFields, fee_estimate_lkr: feeFor(v) }
}

export function fieldById(id: string): Field | undefined {
  return FIELD_BY_ID[id]
}
