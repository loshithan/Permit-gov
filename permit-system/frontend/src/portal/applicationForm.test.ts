import { describe, expect, it } from 'vitest'
import {
  SECTIONS,
  buildApplicationRecord,
  buildCreateCaseRequest,
  buildDrawingMeta,
  buildUploadItems,
  computeFee,
  docTypeFor,
  firstErrorId,
  initialValues,
  validate,
  type Files,
  type Values,
} from './applicationForm'

const pdf = (name: string) => new File(['%PDF-1.4'], name, { type: 'application/pdf' })

function validValues(over: Partial<Values> = {}): Values {
  return {
    ...initialValues(),
    devType: 'New construction',
    authority: 'auth-1',
    siteAddr: '12 Main St',
    ownership: 'Freehold',
    landType: 'private',
    curUse: 'Vacant/bare land',
    propUse: 'Residential - individual house',
    fullName: 'A B Perera',
    nic: '199012345678',
    mobile: '0771234567',
    email: 'a@b.lk',
    corrAddr: '12 Main St',
    landSize: '10',
    floors: '2',
    floorArea: '100',
    qpName: 'Q Architect',
    qpReg: 'ARCH-1',
    qpSigned: 'true',
    certify: 'true',
    ...over,
  }
}

describe('application form schema', () => {
  it('has the 15 numbered sections (7 and 8 share one)', () => {
    expect(SECTIONS.map((s) => s.n)).toEqual(['1', '2', '3', '4', '5', '6', '7 & 8', '9', '10', '11', '12', '13', '14', '15'])
  })

  it('reports every required field when empty (17 + the 2 sign-off/land fields)', () => {
    const errors = validate(initialValues(), {})
    for (const id of ['devType', 'authority', 'siteAddr', 'ownership', 'curUse', 'propUse', 'fullName', 'nic', 'mobile', 'email', 'corrAddr', 'landSize', 'floors', 'floorArea', 'plans', 'qpName', 'qpReg', 'qpSigned', 'certify']) {
      expect(errors[id], id).toBeDefined()
    }
    expect(errors.certify.code).toBe('certify')
    expect(errors.plans.code).toBe('attach')
    expect(firstErrorId(errors)).toBe('devType')
  })

  it('accepts a complete application', () => {
    expect(validate(validValues(), { plans: [pdf('plan.pdf')] })).toEqual({})
  })

  it.each([
    ['199012345V', true],
    ['199012345x', true],
    ['199012345678', true],
    ['12345', false],
    ['19901234567', false],
    ['abcdefghiV', false],
  ])('NIC %s valid=%s', (nic, ok) => {
    const e = validate(validValues({ nic }), { plans: [pdf('p.pdf')] })
    expect(e.nic === undefined).toBe(ok)
  })

  it('validates email, phone, percentage and negative numbers', () => {
    const e = validate(validValues({ email: 'nope', mobile: '12', plotCov: '120', roadWidth: '-3' }), { plans: [pdf('p.pdf')] })
    expect(e.email.code).toBe('email')
    expect(e.mobile.code).toBe('phone')
    expect(e.plotCov).toEqual({ code: 'max', max: 100 })
    expect(e.roadWidth.code).toBe('negative')
  })

  it('does not validate or require fields that are hidden', () => {
    // Deed number is only required for State land; DS only shown for State land.
    expect(validate(validValues({ landType: 'private' }), { plans: [pdf('p.pdf')] }).deedNo).toBeUndefined()
    const state = validate(validValues({ landType: 'State permit' }), { plans: [pdf('p.pdf')] })
    expect(state.deedNo.code).toBe('required')
    expect(state.dsAuthority.code).toBe('choose')
    // a bad VAT-independent hidden email is ignored; seEmail visible always, so check owner-only fields instead
    expect(validate(validValues({ isOwner: 'Yes', ownerDet: '' }), { plans: [pdf('p.pdf')] }).ownerDet).toBeUndefined()
  })

  it('requires a positive land extent', () => {
    expect(validate(validValues({ landSize: '0' }), { plans: [pdf('p.pdf')] }).landSize).toBeDefined()
  })
})

describe('fee estimate', () => {
  it('matches processing fee, SSCL 2.5%, VAT 18% and transport LKR 100/km', () => {
    const f = computeFee(100, 10)
    expect(f.processing).toBe(2000)
    expect(f.sscl).toBe(50)
    expect(f.vat).toBeCloseTo(369)
    expect(f.transport).toBe(1000)
    expect(f.total).toBeCloseTo(3419)
  })
  it('is zero with no inputs', () => {
    expect(computeFee(0, 0).total).toBe(0)
  })
})

describe('mapping onto the permit API', () => {
  it('builds a CreateCaseRequest with applicant profile and land parcel', () => {
    const req = buildCreateCaseRequest(validValues({ lotNo: ' 7 ', zone: 'RES-1', surveyNo: 'SP-9', subdiv: 'No', nic: '199012345v' }), 'si')
    expect(req.authority_id).toBe('auth-1')
    expect(req.preferred_language).toBe('si')
    expect(req.applicant).toEqual({ full_name: 'A B Perera', nic: '199012345V', phone: '0771234567' })
    expect(req.land_parcel).toMatchObject({ type: 'private', ds_authority_id: null, survey_plan_no: 'SP-9', lot_no: '7', extent_perches: 10, ward_or_zone: 'RES-1' })
  })

  it('sends the DS authority only for State land and falls back to the subdivision reference', () => {
    const req = buildCreateCaseRequest(validValues({ landType: 'State grant', dsAuthority: 'ds-1', deedNo: 'G-1', subdiv: 'Yes', subdivRef: 'SUB/22' }), 'en')
    expect(req.land_parcel.ds_authority_id).toBe('ds-1')
    expect(req.land_parcel.deed_or_instrument_no).toBe('G-1')
    expect(req.land_parcel.survey_plan_no).toBe('SUB/22')
  })

  it('files uploads under the right document types', () => {
    const v = validValues()
    expect(docTypeFor('deed', v)).toBe('DEED')
    expect(docTypeFor('deed', { ...v, landType: 'State permit' })).toBe('LDO_PERMIT')
    expect(docTypeFor('deed', { ...v, landType: 'State grant' })).toBe('LDO_GRANT')
    expect(docTypeFor('nicScan', v)).toBe('APPLICANT_ID')
    expect(docTypeFor('locMap', v)).toBe('LOCATION_SKETCH')
    expect(docTypeFor('applDecl', v)).toBe('DECLARATION')
    expect(docTypeFor('rateFile', v)).toBe('RATES_RECEIPT')
    expect(docTypeFor('surveyPlan', v)).toBe('SURVEY_PLAN')
    expect(docTypeFor('subdivFile', v)).toBe('SURVEY_PLAN')
    expect(docTypeFor('slip', v)).toBe('PAYMENT_RECEIPT')
    expect(docTypeFor('up1', v)).toBe('OTHER')
  })

  it('splits attachments into documents and drawings and skips hidden fields', () => {
    const files: Files = {
      plans: [pdf('a.pdf'), pdf('b.pdf')],
      deed: [pdf('deed.pdf')],
      nicScan: [pdf('nic.pdf')],
      rateFile: [pdf('rates.pdf')], // hidden: rateClear is not 'Yes'
      seDrawing: [pdf('struct.pdf')], // hidden: no engineer named
    }
    const items = buildUploadItems(validValues(), files)
    expect(items.map((i) => [i.kind, i.drawingKind ?? i.docType])).toEqual([
      ['document', 'DEED'],
      ['document', 'APPLICANT_ID'],
      ['drawing', 'ARCHITECTURAL'],
      ['drawing', 'ARCHITECTURAL'],
    ])
    const withEngineer = buildUploadItems(validValues({ seName: 'E Eng' }), files)
    expect(withEngineer.some((i) => i.drawingKind === 'STRUCTURAL')).toBe(true)
  })

  it('builds drawing sign-off metadata and declared metrics', () => {
    const v = validValues({ height: '8.5', plotCov: '45', bdFront: '3', bdRear: '2', bdLeft: '1', bdRight: '', seName: 'E Eng', seReg: 'ENG-7', seSigned: 'true' })
    const meta = buildDrawingMeta(v, 'ARCHITECTURAL')
    expect(meta).toMatchObject({ drawing_kind: 'ARCHITECTURAL', architect_reg_no: 'ARCH-1', architect_signed: true, engineer_reg_no: 'ENG-7', engineer_signed: true })
    expect(meta.declared_metrics).toEqual({
      floor_area_sqm: 100,
      storeys: 2,
      height_m: 8.5,
      plot_coverage_pct: 45,
      setbacks_m: { front: 3, rear: 2, left: 1, right: null },
    })
    // No engineer named -> no engineer sign-off sent.
    expect(buildDrawingMeta(validValues({ seReg: 'ENG-7', seSigned: 'true' }), 'ARCHITECTURAL')).toMatchObject({ engineer_reg_no: null, engineer_signed: false })
  })

  it('records only visible, non-empty values in the application record', () => {
    const rec = buildApplicationRecord(validValues({ rateNo: 'should be hidden', ownerDet: 'hidden too' }), { plans: [pdf('a.pdf')] }) as {
      application: Record<string, Record<string, string>>
      attachments: Record<string, string[]>
    }
    expect(rec.application['2'].fullName).toBe('A B Perera')
    expect(rec.application['1'].rateNo).toBeUndefined()
    expect(rec.application['2'].ownerDet).toBeUndefined()
    expect(rec.attachments.plans).toEqual(['a.pdf'])
  })
})
