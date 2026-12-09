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

test.describe('Applicant intake is trilingual', () => {
  for (const lng of ['si', 'ta', 'en'] as const) {
    test(`intake wizard renders in ${lng}`, async ({ page }) => {
      await login(page, 'applicant@example.lk')
      await page.getByTestId(`lang-${lng}`).click()

      await expect(page.getByRole('heading', { name: tr(lng, 'portal.title') })).toBeVisible()
      await page.getByTestId('new-application').click()
      await expect(page.getByRole('heading', { name: tr(lng, 'intake.title') })).toBeVisible()

      // Fill land details (first real authority option) and create the draft.
      await page.locator('#authority').selectOption({ index: 1 })
      await page.locator('#deed-no').fill('DEED-E2E-001')
      await page.locator('#survey-no').fill('SP-E2E-001')
      await page.locator('#extent').fill('10')
      await page.getByTestId('create-case').click()

      // Checklist arrives in the chosen language (server-localised) and fee note is shown if configured.
      await expect(page.getByTestId('step-documents')).toBeVisible()
      await expect(page.getByRole('heading', { name: tr(lng, 'intake.checklistTitle') })).toBeVisible()
      await expect(page.getByTestId('checklist-item').first()).toBeVisible()

      // Submit gate stays closed until documents, a signed drawing and the pre-check are done.
      await page.getByRole('button', { name: new RegExp(`5\\. ${tr(lng, 'intake.step.submit')}`) }).click()
      await expect(page.getByTestId('submit-case')).toBeDisabled()
    })
  }

  test('drawing upload requires architect registration number and signature confirmation', async ({ page }) => {
    await login(page, 'applicant@example.lk')
    await page.getByTestId('new-application').click()
    await page.locator('#authority').selectOption({ index: 1 })
    await page.locator('#deed-no').fill('DEED-E2E-002')
    await page.locator('#survey-no').fill('SP-E2E-002')
    await page.locator('#extent').fill('12')
    await page.getByTestId('create-case').click()
    await page.getByRole('button', { name: new RegExp(`3\\. ${tr('en', 'intake.step.drawings')}`) }).click()

    await page.getByTestId('upload-drawing').setInputFiles({ name: 'plan.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 e2e') })
    const upload = page.getByTestId('upload-drawing-button')
    await expect(upload).toBeDisabled()
    await page.locator('#arch-reg').fill('ARCH-1234')
    await expect(upload).toBeDisabled()
    await page.getByLabel(tr('en', 'intake.architectSigned')).check()
    await expect(upload).toBeEnabled()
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
