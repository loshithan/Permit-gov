/**
 * US1 end-to-end tests: trilingual applicant intake and the officer departure-reason gate.
 *
 * These tests assume a running stack with seeded dev users (API.md):
 *   1. backend:   cd ../backend && AUTH_MODE=dev <start the API on :8000>   (with seeded demo data)
 *   2. frontend:  pnpm run dev                                              (serves :5173, proxies /api -> :8000)
 *   3. browsers:  pnpm exec playwright install chromium
 *   4. run:       pnpm run test:e2e        (override the URL with E2E_BASE_URL=...)
 *
 * The officer test needs at least one case in DECISION_PENDING visible to la.auth@example.lk;
 * it skips itself when the queue is empty.
 */
import fs from 'node:fs'
import path from 'node:path'
import { expect, test, type Page } from '@playwright/test'

type Json = { [k: string]: string | Json }
const load = (lng: string) => JSON.parse(fs.readFileSync(path.resolve(process.cwd(), `src/i18n/${lng}.json`), 'utf8')) as Json
const bundles: Record<string, Json> = { en: load('en'), si: load('si'), ta: load('ta') }

function tr(lng: string, key: string): string {
  let cur: string | Json = bundles[lng]
  for (const part of key.split('.')) cur = (cur as Json)[part]
  return cur as string
}

async function login(page: Page, email: string) {
  await page.goto('/')
  await page.locator('#dev-user').selectOption(email)
  await page.getByTestId('login-submit').click()
  await expect(page.getByTestId('current-user')).toBeVisible()
}

/** Fill every required field of the Building Application form (private land, plans attached, qualified person signed). */
async function fillApplication(page: Page, suffix: string) {
  await page.getByRole('radio', { name: 'New construction' }).check({ force: true })
  await page.locator('#authority').selectOption({ index: 1 })
  await page.locator('#f-siteAddr').fill('12 Test Road, Colombo')
  await page.getByRole('radio', { name: 'Freehold' }).check({ force: true })
  await page.locator('#f-deedNo').fill(`DEED-${suffix}`)
  await page.locator('#f-curUse').selectOption('Vacant/bare land')
  await page.locator('#f-propUse').selectOption('Residential - individual house')
  await page.locator('#f-fullName').fill('E2E Applicant')
  await page.locator('#f-nic').fill('199012345678')
  await page.locator('#f-mobile').fill('0771234567')
  await page.locator('#f-email').fill('e2e@example.lk')
  await page.locator('#f-corrAddr').fill('12 Test Road, Colombo')
  await page.locator('#f-landSize').fill('10')
  await page.locator('input[name="subdiv"][value="No"]').check({ force: true })
  await page.locator('#f-surveyNo').fill(`SP-${suffix}`)
  await page.locator('#f-floors').fill('2')
  await page.locator('#f-floorArea').fill('100')
  await page.getByTestId('file-plans').setInputFiles({ name: 'plan.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 e2e') })
  await page.locator('#f-qpName').fill('E2E Architect')
  await page.locator('#f-qpReg').fill('ARCH-1234')
  await page.locator('#f-qpSigned').check()
  await page.locator('#f-certify').check()
}

test.describe('Applicant intake is trilingual', () => {
  for (const lng of ['si', 'ta', 'en'] as const) {
    test(`building application renders and saves in ${lng}`, async ({ page }) => {
      await login(page, 'applicant@example.lk')
      await page.getByTestId(`lang-${lng}`).click()

      await expect(page.getByRole('heading', { name: tr(lng, 'portal.title') })).toBeVisible()
      await page.getByTestId('new-application').click()
      await expect(page.getByRole('heading', { name: tr(lng, 'intake.title') })).toBeVisible()
      await expect(page.getByTestId('application-form')).toBeVisible()

      await fillApplication(page, `${lng}-${Date.now()}`)
      await page.getByTestId('review-application').click()
      await expect(page.getByTestId('application-summary')).toBeVisible()
      await page.getByTestId('create-case').click()

      // Saving goes straight to the pre-check. This form attached no deed/ID/etc., so the authority's checklist
      // asks for the missing documents there (server-localised).
      await expect(page.getByTestId('step-precheck')).toBeVisible()
      await expect(page.getByRole('heading', { name: tr(lng, 'intake.precheckTitle') })).toBeVisible()
      await expect(page.getByTestId('missing-documents')).toBeVisible()
      await expect(page.getByTestId('checklist-item').first()).toBeVisible()

      // Only three steps remain: form, pre-check, submit. The gate stays closed until documents and pre-check are done.
      await expect(page.getByRole('button', { name: /^\d\. / })).toHaveCount(3)
      await page.getByRole('button', { name: new RegExp(`3\\. ${tr(lng, 'intake.step.submit')}`) }).click()
      await expect(page.getByTestId('submit-case')).toBeDisabled()
    })
  }

  test('review is blocked until required fields are filled, and errors are highlighted', async ({ page }) => {
    await login(page, 'applicant@example.lk')
    await page.getByTestId('new-application').click()
    await page.getByTestId('review-application').click()
    await expect(page.getByRole('alert').first()).toBeVisible()
    await expect(page.getByTestId('application-summary')).toHaveCount(0)
    await expect(page.locator('#f-certify')).toHaveAttribute('aria-invalid', 'true')

    await page.locator('#f-nic').fill('12345')
    await page.getByTestId('review-application').click()
    await expect(page.locator('#e-nic')).toContainText(tr('en', 'intake.form.err.nic'))
  })

  test('conditional fields and the live fee estimate', async ({ page }) => {
    await login(page, 'applicant@example.lk')
    await page.getByTestId('new-application').click()
    await expect(page.locator('#f-prevPlan')).toHaveCount(0)
    await page.getByRole('radio', { name: 'Alteration' }).check({ force: true })
    await expect(page.locator('#f-prevPlan')).toBeVisible()

    await page.locator('#f-floorArea').fill('100')
    await page.locator('#f-distKm').fill('10')
    await expect(page.getByTestId('fee-table')).toContainText('LKR 3,419.00')
  })

  test('there are no documents or drawings tabs; sign-off from the form is carried to the submit step', async ({ page }) => {
    await login(page, 'applicant@example.lk')
    await page.getByTestId('new-application').click()
    await fillApplication(page, `signoff-${Date.now()}`)
    await page.getByTestId('review-application').click()
    await page.getByTestId('create-case').click()
    await expect(page.getByTestId('step-precheck')).toBeVisible()
    await expect(page.getByRole('button', { name: new RegExp(tr('en', 'intake.step.documents')) })).toHaveCount(0)
    await expect(page.getByRole('button', { name: new RegExp(tr('en', 'intake.step.drawings')) })).toHaveCount(0)

    await page.getByRole('button', { name: new RegExp(`3\\. ${tr('en', 'intake.step.submit')}`) }).click()
    await expect(page.locator('#arch-reg')).toHaveValue('ARCH-1234')
    await expect(page.getByLabel(tr('en', 'intake.architectSigned'))).toBeChecked()
    // The signed drawing came from the form's plans upload.
    await expect(page.getByText(tr('en', 'intake.gate.drawing'))).toContainText('✓')
    await page.locator('#arch-reg').fill('')
    await expect(page.getByText(tr('en', 'intake.gate.signature'))).toContainText('✗')
  })

  test('complete application: save -> pre-check -> submit', async ({ page }) => {
    await login(page, 'applicant@example.lk')
    await page.getByTestId('new-application').click()
    const pdf = { name: 'doc.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 e2e') }
    await fillApplication(page, `full-${Date.now()}`)
    await page.locator('#f-zone').fill('RES-1')
    await page.locator('#f-height').fill('5')
    // One storey / 80 sq.m keeps this below the ruleset's chartered-engineer threshold.
    await page.locator('#f-floors').fill('1')
    await page.locator('#f-floorArea').fill('80')
    await page.locator('input[name="rateClear"][value="Yes"]').check({ force: true })
    for (const id of ['deed', 'nicScan', 'locMap', 'applDecl', 'surveyPlan', 'rateFile']) await page.getByTestId(`file-${id}`).setInputFiles(pdf)
    await page.getByTestId('review-application').click()
    await page.getByTestId('create-case').click()

    // Everything the checklist needs was uploaded from the form: no extra document requests, pre-check starts by itself.
    await expect(page.getByTestId('step-precheck')).toBeVisible({ timeout: 30_000 })
    await expect(page.getByTestId('missing-documents')).toHaveCount(0)
    await expect(page.getByTestId('continue-to-submit')).toBeEnabled()
    await page.getByTestId('continue-to-submit').click()

    await expect(page.getByTestId('step-submit')).toBeVisible()
    await expect(page.getByTestId('submit-case')).toBeDisabled() // not until the applicant confirms
    await page.getByTestId('applicant-confirm').check()
    await expect(page.getByTestId('submit-case')).toBeEnabled()
    await page.getByTestId('submit-case').click()
    await expect(page.getByTestId('state-badge').first()).toBeVisible({ timeout: 30_000 })
  })
})

const png = { name: 'nic.png', mimeType: 'image/png', buffer: Buffer.from('89504e470d0a1a0a', 'hex') }
const ocrJson = (docType: string, fields: Record<string, [string | null, number]>) => ({
  doc_type: docType,
  model_id: 'mock',
  legibility: 0.9,
  fields: Object.fromEntries(Object.entries(fields).map(([k, [value, confidence]]) => [k, { value, confidence }])),
})

test.describe('OCR autofill from uploaded documents', () => {
  test('auto-fills confident fields and highlights the rest for manual entry', async ({ page }) => {
    await page.route('**/api/v1/ocr/extract', (route) =>
      route.fulfill({ json: ocrJson('NIC', { full_name: ['Nimal Perera', 0.97], nic: ['90123456?V', 0.4], address: [null, 0] }) }),
    )
    await login(page, 'applicant@example.lk')
    await page.getByTestId('new-application').click()
    await page.getByTestId('file-nicScan').setInputFiles(png)

    await expect(page.locator('#f-fullName')).toHaveValue('Nimal Perera')
    await expect(page.getByTestId('ocr-auto-fullName')).toBeVisible()
    await expect(page.getByTestId('ocr-status-nicScan')).toContainText('1')

    // Not sure -> left empty and highlighted; the model's guess is offered but not applied.
    await expect(page.locator('#f-nic')).toHaveValue('')
    await expect(page.getByTestId('ocr-manual-nic')).toContainText(tr('en', 'intake.form.ocr.guess').replace('{{value}}', '90123456?V'))
    await expect(page.getByTestId('ocr-manual-corrAddr')).toBeVisible()

    // Typing clears the highlight.
    await page.locator('#f-nic').fill('901234567V')
    await expect(page.getByTestId('ocr-manual-nic')).toHaveCount(0)
  })

  test('never overwrites typed values and flags a conflict', async ({ page }) => {
    await page.route('**/api/v1/ocr/extract', (route) => route.fulfill({ json: ocrJson('NIC', { full_name: ['Other Person', 0.99], nic: ['901234567V', 0.99], address: ['1 Road', 0.9] }) }))
    await login(page, 'applicant@example.lk')
    await page.getByTestId('new-application').click()
    await page.locator('#f-fullName').fill('Typed Name')
    await page.getByTestId('file-nicScan').setInputFiles(png)

    await expect(page.locator('#f-nic')).toHaveValue('901234567V')
    await expect(page.locator('#f-fullName')).toHaveValue('Typed Name')
    const conflict = page.getByTestId('ocr-conflict-fullName')
    await expect(conflict).toContainText('Other Person')
    await conflict.getByRole('button').click()
    await expect(page.locator('#f-fullName')).toHaveValue('Other Person')
    await expect(page.getByTestId('ocr-conflict-fullName')).toHaveCount(0)
  })

  test('falls back to manual entry when OCR is unavailable', async ({ page }) => {
    await page.route('**/api/v1/ocr/extract', (route) =>
      route.fulfill({ status: 503, json: { detail: { code: 'OCR_UNAVAILABLE', message: 'automatic reading is unavailable' } } }),
    )
    await login(page, 'applicant@example.lk')
    await page.getByTestId('new-application').click()
    await page.getByTestId('file-nicScan').setInputFiles(png)
    await expect(page.getByTestId('ocr-status-nicScan')).toContainText(tr('en', 'intake.form.ocr.failed'))
    for (const id of ['fullName', 'nic', 'corrAddr']) await expect(page.getByTestId(`ocr-manual-${id}`)).toBeVisible()
    // The applicant can still complete the field by hand.
    await page.locator('#f-fullName').fill('By Hand')
    await expect(page.getByTestId('ocr-manual-fullName')).toHaveCount(0)
  })

  test('file types OCR cannot read are not sent to the model', async ({ page }) => {
    let called = false
    await page.route('**/api/v1/ocr/extract', (route) => {
      called = true
      return route.fulfill({ json: ocrJson('DEED', {}) })
    })
    await login(page, 'applicant@example.lk')
    await page.getByTestId('new-application').click()
    await page.getByTestId('file-deed').setInputFiles({ name: 'deed.dwg', mimeType: 'application/octet-stream', buffer: Buffer.from('x') })
    await expect(page.getByTestId('ocr-status-deed')).toContainText(tr('en', 'intake.form.ocr.unsupported'))
    await expect(page.getByTestId('ocr-manual-deedNo')).toBeVisible()
    expect(called).toBe(false)
  })

  test('survey plan reading fills the site and survey fields', async ({ page }) => {
    await page.route('**/api/v1/ocr/extract', (route) =>
      route.fulfill({ json: ocrJson('SURVEY_PLAN', { survey_plan_no: ['4521/2019', 0.98], lot_no: ['7', 0.95], extent_perches: ['52.5', 0.95], surveyor_name: ['T. R. Fernando', 0.9], survey_date: ['2019-03-14', 0.9], gn_division: [null, 0] }) }),
    )
    await login(page, 'applicant@example.lk')
    await page.getByTestId('new-application').click()
    await page.locator('input[name="subdiv"][value="No"]').check({ force: true })
    await page.getByTestId('file-surveyPlan').setInputFiles(png)
    await expect(page.locator('#f-surveyNo')).toHaveValue('4521/2019')
    await expect(page.locator('#f-landSize')).toHaveValue('52.5')
    await expect(page.locator('#f-surveyor')).toHaveValue('T. R. Fernando')
    await expect(page.locator('#f-surveyDate')).toHaveValue('2019-03-14')
    await expect(page.getByTestId('ocr-manual-gnDiv')).toBeVisible()
  })
})

test.describe('Officer departure-reason gate', () => {
  test('LA authorised officer cannot depart from the recommendation without a >=10 char rationale', async ({ page }) => {
    await login(page, 'la.auth@example.lk')
    const items = page.getByTestId('queue-item')
    await expect(page.getByTestId('case-queue')).toBeVisible()
    // wait for the queue fetch to settle (an item or the empty message) before counting
    await expect(items.first().or(page.getByText(tr('en', 'queue.empty')))).toBeVisible()
    test.skip((await items.count()) === 0, 'No DECISION_PENDING case seeded for la.auth@example.lk')

    await items.first().click()
    const card = page.getByTestId('handover-card')
    await expect(card).toBeVisible()
    for (const key of ['handover.summary', 'handover.evidence', 'handover.citedRules', 'handover.recommendation', 'handover.options']) {
      await expect(card.getByText(tr('en', key), { exact: true })).toBeVisible()
    }

    // Choose any option that is not the agent recommendation.
    const recommendation = (await page.getByTestId('agent-recommendation').innerText()).trim()
    const radios = card.getByRole('radio')
    const total = await radios.count()
    let chosen = false
    for (let i = 0; i < total; i++) {
      const label = (await radios.nth(i).locator('xpath=..').innerText()).trim()
      if (!label.startsWith(recommendation)) {
        await radios.nth(i).check()
        chosen = true
        break
      }
    }
    expect(chosen).toBe(true)

    const submit = page.getByTestId('submit-decision')
    await expect(submit).toBeDisabled()

    const rationale = page.locator('#rationale')
    await rationale.fill('too short') // 9 chars
    await expect(submit).toBeDisabled()
    await rationale.fill('Site conditions require a different course of action.')
    await expect(submit).toBeEnabled()

    await submit.click()
    await expect(page.getByTestId('decision-result')).toContainText(tr('en', 'decision.departureLogged'))
  })
})
