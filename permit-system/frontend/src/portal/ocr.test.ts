import { describe, expect, it } from 'vitest'
import type { OcrResult } from '../api/types'
import { initialValues, buildApplicationRecord } from './applicationForm'
import { OCR_CONFIDENCE_THRESHOLD, OCR_SOURCES, applyOcr, dropFlagsFrom, failureFlags, ocrMime } from './ocr'

const result = (docType: OcrResult['doc_type'], fields: Record<string, [string | null, number]>): OcrResult => ({
  doc_type: docType,
  model_id: 'test',
  legibility: 0.9,
  fields: Object.fromEntries(Object.entries(fields).map(([k, [value, confidence]]) => [k, { value, confidence }])),
})

describe('applyOcr', () => {
  it('fills confident readings into empty fields and marks them for verification', () => {
    const r = result('NIC', { full_name: ['Nimal Perera', 0.97], nic: ['901234567V', 0.95], address: ['12 Galle Rd', 0.9] })
    const { fills, flags } = applyOcr('nicScan', r, initialValues())
    expect(fills).toEqual({ fullName: 'Nimal Perera', nic: '901234567V', corrAddr: '12 Galle Rd' })
    expect(flags.nic).toMatchObject({ status: 'auto', from: 'nicScan', docType: 'NIC', value: '901234567V' })
  })

  it('flags fields it is not sure about as manual entry and leaves them empty', () => {
    const r = result('NIC', { full_name: ['Nimal Perera', 0.97], nic: ['90123456?V', 0.4], address: [null, 0] })
    const { fills, flags } = applyOcr('nicScan', r, initialValues())
    expect(fills).toEqual({ fullName: 'Nimal Perera' })
    expect(flags.nic).toMatchObject({ status: 'manual', value: '90123456?V', confidence: 0.4 }) // guess kept for "Use this"
    expect(flags.corrAddr).toMatchObject({ status: 'manual' })
    expect(flags.corrAddr.value).toBeUndefined()
  })

  it('uses the confidence threshold inclusively', () => {
    const at = result('DEED', { deed_no: ['D-1', OCR_CONFIDENCE_THRESHOLD] })
    const below = result('DEED', { deed_no: ['D-1', OCR_CONFIDENCE_THRESHOLD - 0.01] })
    expect(applyOcr('deed', at, initialValues()).fills.deedNo).toBe('D-1')
    expect(applyOcr('deed', below, initialValues()).fills.deedNo).toBeUndefined()
  })

  it('never overwrites what the applicant typed', () => {
    const v = { ...initialValues(), fullName: 'Typed Name' }
    const { fills, flags } = applyOcr('nicScan', result('NIC', { full_name: ['Other Person', 0.99] }), v)
    expect(fills.fullName).toBeUndefined()
    expect(flags.fullName).toMatchObject({ status: 'conflict', value: 'Other Person' })
  })

  it('stays quiet when the typed value matches (ignoring case and punctuation) or the reading is unsure', () => {
    const v = { ...initialValues(), nic: '901234567v', surveyNo: 'SP/22' }
    const matching = applyOcr('nicScan', result('NIC', { nic: ['901234567V', 0.99] }), v)
    expect(matching.flags.nic).toBeUndefined()
    const unsure = applyOcr('surveyPlan', result('SURVEY_PLAN', { survey_plan_no: ['SP-99', 0.3] }), v)
    expect(unsure.flags.surveyNo).toBeUndefined()
  })

  it('maps survey plan and deed readings onto the right form fields', () => {
    const v = initialValues()
    const sp = applyOcr('surveyPlan', result('SURVEY_PLAN', { survey_plan_no: ['SP-1', 0.9], lot_no: ['4', 0.9], extent_perches: ['12.5', 0.9], surveyor_name: ['K Silva', 0.9], survey_date: ['2021-03-09', 0.9], gn_division: ['Nugegoda', 0.9] }), v)
    expect(sp.fills).toEqual({ surveyNo: 'SP-1', lotNo: '4', landSize: '12.5', surveyor: 'K Silva', surveyDate: '2021-03-09', gnDiv: 'Nugegoda' })
    // A later deed reading that disagrees with the survey plan is flagged, not overwritten.
    const deed = applyOcr('deed', result('DEED', { deed_no: ['D-7', 0.9], lot_no: ['5', 0.95] }), { ...v, ...sp.fills })
    expect(deed.fills).toEqual({ deedNo: 'D-7' })
    expect(deed.flags.lotNo).toMatchObject({ status: 'conflict', value: '5' })
  })

  it('every mapped form field exists in the schema', async () => {
    const { fieldById } = await import('./applicationForm')
    for (const src of Object.values(OCR_SOURCES)) for (const id of Object.values(src.map)) expect(fieldById(id), id).toBeDefined()
  })
})

describe('failure handling', () => {
  it('flags only the still-empty fields a document feeds', () => {
    const flags = failureFlags('nicScan', { ...initialValues(), fullName: 'Typed' })
    expect(Object.keys(flags).sort()).toEqual(['corrAddr', 'nic'])
    expect(flags.nic.status).toBe('manual')
  })

  it('drops the flags that came from one upload only', () => {
    const all = { ...failureFlags('nicScan', initialValues()), ...failureFlags('deed', initialValues()) }
    const left = dropFlagsFrom(all, 'nicScan')
    expect(Object.values(left).every((f) => f.from === 'deed')).toBe(true)
  })
})

describe('ocrMime', () => {
  it.each([
    [{ name: 'nic.jpg', type: 'image/jpeg' }, 'image/jpeg'],
    [{ name: 'scan.PDF', type: '' }, 'application/pdf'],
    [{ name: 'photo.jpeg', type: 'application/octet-stream' }, 'image/jpeg'],
    [{ name: 'plan.dwg', type: '' }, null],
    [{ name: 'letter.docx', type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' }, null],
  ])('%j -> %s', (file, expected) => {
    expect(ocrMime(file)).toBe(expected)
  })
})

describe('application record provenance', () => {
  it('records which fields were read by OCR', () => {
    const rec = buildApplicationRecord(initialValues(), {}, { nic: { status: 'auto', docType: 'NIC', confidence: 0.95 } }) as { ocr: Record<string, unknown> }
    expect(rec.ocr.nic).toEqual({ status: 'auto', document: 'NIC', confidence: 0.95 })
  })
})
