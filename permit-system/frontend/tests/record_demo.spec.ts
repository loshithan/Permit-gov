/**
 * Records the demo clips (video only; narration is added later) against a running stack.
 *
 *   RECORD_DEMO=1 E2E_BASE_URL=http://localhost:8080 npx playwright test record_demo --workers=1
 *
 * Skipped unless RECORD_DEMO is set, so the normal e2e run does not record or create demo cases.
 *
 * Output: docs/demo-recordings/<clip>.webm plus cue-sheet.md with a timestamp for every step.
 * Uses the specimen documents in docs/test-data. Each run creates real cases in the database.
 */
import { execSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { expect, test, type Browser, type BrowserContext, type Locator, type Page } from '@playwright/test'

const ROOT = path.resolve(process.cwd(), '..')
const DATA = path.join(ROOT, 'docs', 'test-data')
const OUT = path.join(ROOT, 'docs', 'demo-recordings')
const POS = (f: string) => path.join(DATA, 'positive', f)
const NEG = (f: string) => path.join(DATA, 'negative', f)
const SIZE = { width: 1280, height: 720 }
const ONLY = process.env.DEMO_ONLY // "positive" | "checks" | "negative"

const CURSOR = `(() => {
  const add = () => {
    if (document.getElementById('__cur')) return
    const c = document.createElement('div'); c.id = '__cur'
    c.style.cssText = 'position:fixed;z-index:2147483647;width:22px;height:22px;border-radius:50%;background:rgba(255,170,0,.5);border:2px solid #b45309;pointer-events:none;transform:translate(-50%,-50%);transition:left .28s ease,top .28s ease,width .12s,height .12s;left:640px;top:360px'
    document.body.appendChild(c)
    document.addEventListener('mousemove', (e) => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px' }, true)
    document.addEventListener('mousedown', () => { c.style.width = '34px'; c.style.height = '34px' }, true)
    document.addEventListener('mouseup', () => { c.style.width = '22px'; c.style.height = '22px' }, true)
  }
  if (document.body) add(); else document.addEventListener('DOMContentLoaded', add)
})()`

interface Clip {
  name: string
  title: string
  ctx: BrowserContext
  page: Page
  t0: number
  cues: [number, string][]
}
const sheet: { file: string; title: string; seconds: number; cues: [number, string][] }[] = []

async function startClip(browser: Browser, name: string, title: string): Promise<Clip> {
  const ctx = await browser.newContext({ viewport: SIZE, recordVideo: { dir: OUT, size: SIZE } })
  await ctx.addInitScript(CURSOR)
  const page = await ctx.newPage()
  return { name, title, ctx, page, t0: Date.now(), cues: [] }
}
const cue = (c: Clip, label: string) => {
  const s = (Date.now() - c.t0) / 1000
  c.cues.push([s, label])
  console.log(`  [${c.name} ${s.toFixed(1)}s] ${label}`)
}
async function endClip(c: Clip) {
  await c.page.waitForTimeout(1500)
  const seconds = (Date.now() - c.t0) / 1000
  const video = c.page.video()
  await c.ctx.close()
  const target = path.join(OUT, `${c.name}.webm`)
  if (video) {
    fs.rmSync(target, { force: true })
    fs.renameSync(await video.path(), target)
  }
  sheet.push({ file: `${c.name}.webm`, title: c.title, seconds, cues: c.cues })
}

const wait = (page: Page, ms: number) => page.waitForTimeout(ms)
/** Local recording aid: has the intake pre-check of the newest case completed? (reads the dev database) */
function precheckDone(): boolean {
  try {
    const out = execSync(
      `docker compose exec -T postgres psql -U permit -d permit -t -A -c "select count(*) from agent_actions where agent_name='completeness_agent' and case_id=(select id from cases order by created_at desc limit 1)"`,
      { cwd: ROOT, encoding: 'utf8', timeout: 20_000, stdio: ['ignore', 'pipe', 'ignore'] },
    )
    return Number(out.trim()) > 0
  } catch {
    return true // cannot tell: do not hold the recording
  }
}
async function show(loc: Locator) {
  await loc.evaluate((el) => el.scrollIntoView({ behavior: 'smooth', block: 'center' }))
  await loc.page().waitForTimeout(650)
}
async function click(loc: Locator, after = 450) {
  await show(loc)
  await loc.hover({ force: true })
  await loc.page().waitForTimeout(320)
  await loc.click({ force: true })
  await loc.page().waitForTimeout(after)
}
async function type(loc: Locator, text: string, delay = 28) {
  await show(loc)
  await loc.hover()
  await loc.click()
  await loc.fill('')
  await loc.pressSequentially(text, { delay })
  await loc.page().waitForTimeout(250)
}
const field = (page: Page, id: string) => page.locator(`#f-${id}`)
const radio = (page: Page, fieldId: string, label: string) =>
  page.locator(`[data-field="${fieldId}"] label`).filter({ hasText: new RegExp(`^${label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}$`) })
async function upload(page: Page, id: string, file: string, waitOcr = true) {
  const input = page.getByTestId(`file-${id}`)
  await show(input)
  await input.hover()
  await wait(page, 300)
  await input.setInputFiles(file)
  await page.mouse.move(1215, 330) // park the cursor so it does not cover the result
  if (waitOcr) {
    await expect(page.getByTestId(`ocr-status-${id}`)).toBeVisible({ timeout: 15_000 })
    await expect(page.getByTestId(`ocr-status-${id}`)).not.toContainText('Reading', { timeout: 120_000 })
  }
  await wait(page, 900)
}
async function login(page: Page, email: string) {
  await page.goto('/')
  await wait(page, 900)
  await page.locator('#dev-user').hover()
  await page.locator('#dev-user').selectOption(email)
  await wait(page, 600)
  await click(page.getByTestId('login-submit'))
  await expect(page.getByTestId('current-user')).toBeVisible()
  await wait(page, 900)
}

interface Scenario {
  deed: string
  survey: string
  nic: string
  drawing: string
  front: string
  rear: string
}

/** Applicant fills the Building Application with document autofill, then pre-check and submit. Returns the case reference. */
async function applicantJourney(c: Clip, s: Scenario): Promise<string> {
  const { page } = c
  cue(c, 'Applicant signs in')
  await login(page, 'applicant@example.lk')
  cue(c, 'Opens a new building application')
  await click(page.getByTestId('new-application'), 1200)

  cue(c, 'Section 1: type of development, local authority, ownership')
  await click(radio(page, 'devType', 'New construction'))
  await show(page.locator('#authority'))
  await page.locator('#authority').selectOption({ label: 'Pilot Municipal Council' })
  await wait(page, 500)
  await type(field(page, 'zone'), 'RES-1')
  await click(radio(page, 'ownership', 'Freehold'))

  cue(c, 'Uploads the deed: fields are read from the document')
  await upload(page, 'deed', s.deed)
  await show(field(page, 'deedNo'))
  await wait(page, 1600)
  await show(field(page, 'siteAddr'))
  await wait(page, 1200)
  if (!(await field(page, 'siteAddr').inputValue())) await type(field(page, 'siteAddr'), 'No. 42/7, Station Road, Dehiwala')
  if (!(await field(page, 'deedNo').inputValue())) await type(field(page, 'deedNo'), '1842')

  await show(field(page, 'curUse'))
  await field(page, 'curUse').selectOption('Vacant/bare land')
  await wait(page, 350)
  await field(page, 'propUse').selectOption('Residential - individual house')
  await wait(page, 350)
  await click(radio(page, 'rateClear', 'Yes'))
  await upload(page, 'rateFile', POS('rates_receipt.png'), false)

  cue(c, 'Section 2: uploads the identity card: name, number and address are filled in')
  await upload(page, 'nicScan', s.nic)
  await show(field(page, 'fullName'))
  await wait(page, 1800)
  if (!(await field(page, 'fullName').inputValue())) await type(field(page, 'fullName'), 'KASUN FERNANDO')
  if (!(await field(page, 'nic').inputValue())) await type(field(page, 'nic'), '199012300002')
  if (!(await field(page, 'corrAddr').inputValue())) await type(field(page, 'corrAddr'), 'No. 18, Anderson Road, Kalubowila, Dehiwala')
  await type(field(page, 'mobile'), '0771234567')
  await type(field(page, 'email'), 'kasun@example.lk')
  await upload(page, 'applDecl', POS('applicant_declaration.png'), false)

  cue(c, 'Section 3: location sketch')
  await upload(page, 'locMap', POS('location_sketch.png'), false)

  cue(c, 'Section 4: uploads the survey plan: plan number, lot, extent, surveyor and date are filled in')
  await click(radio(page, 'subdiv', 'No'))
  await upload(page, 'surveyPlan', s.survey)
  await show(field(page, 'landSize'))
  await wait(page, 1800)
  if (!(await field(page, 'landSize').inputValue())) await type(field(page, 'landSize'), '6.25')
  if (!(await field(page, 'surveyNo').inputValue())) await type(field(page, 'surveyNo'), '4821')
  if (!(await field(page, 'lotNo').inputValue())) await type(field(page, 'lotNo'), '07')
  await show(field(page, 'surveyor'))
  await wait(page, 1200)

  cue(c, 'Sections 5 and 6: boundary distances and building details')
  await type(field(page, 'bdFront'), s.front)
  await type(field(page, 'bdRear'), s.rear)
  await type(field(page, 'bdLeft'), '1.5')
  await type(field(page, 'bdRight'), '1.5')
  await type(field(page, 'floors'), '1')
  await type(field(page, 'floorArea'), '100')
  await type(field(page, 'height'), '6')
  await type(field(page, 'plotCov'), '40')
  await upload(page, 'plans', s.drawing, false)

  cue(c, 'Section 11: qualified person and signature')
  await type(field(page, 'qpName'), 'E2E Architect')
  await type(field(page, 'qpReg'), 'ARCH-1')
  await click(field(page, 'qpSigned'))

  cue(c, 'Section 15: fee is calculated live')
  await type(field(page, 'distKm'), '10')
  await show(page.getByTestId('fee-table'))
  await wait(page, 2200)
  await click(field(page, 'certify'))

  cue(c, 'Review application: printable summary')
  await click(page.getByTestId('review-application'), 1200)
  await expect(page.getByTestId('application-summary')).toBeVisible()
  await wait(page, 1500)
  await page.mouse.wheel(0, 700)
  await wait(page, 1500)

  cue(c, 'Save and continue: draft created, documents and drawings uploaded')
  await click(page.getByTestId('create-case'), 800)
  await expect(page.getByTestId('step-documents')).toBeVisible({ timeout: 120_000 })
  // Request the pre-check first, then walk through the other steps while it runs in the background.
  await wait(page, 1200)
  await click(page.getByRole('button', { name: /^4\. / }), 1000)
  cue(c, 'Pre-check requested: it runs in the background')
  await click(page.getByTestId('run-precheck'), 3000)
  await click(page.getByRole('button', { name: /^2\. / }), 1500)
  cue(c, 'Documents step: the checklist is already satisfied from the form')
  await wait(page, 4000)
  for (let i = 0; i < 3; i++) {
    await page.mouse.wheel(0, 260)
    await wait(page, 3200)
  }
  await page.mouse.wheel(0, -900)
  await wait(page, 1500)
  await click(page.getByRole('button', { name: /^3\. / }), 1800)
  cue(c, 'Drawings step: plan and architect sign-off carried over')
  await wait(page, 5000)
  await page.mouse.wheel(0, 300)
  await wait(page, 5000)
  await page.mouse.wheel(0, -300)
  await click(page.getByRole('button', { name: /^4\. / }), 1500)
  cue(c, 'Back on the pre-check step')
  // Move on once the pre-check has really finished (the applicant screen does not show its result).
  for (let i = 0; i < 30 && !precheckDone(); i++) await wait(page, 3000)
  await wait(page, 1500)
  await click(page.getByRole('button', { name: /^5\. / }), 1500)
  cue(c, 'Submit step: all checks green, applicant confirms and submits')
  await wait(page, 1500)
  await click(page.getByTestId('applicant-confirm'))
  await click(page.getByTestId('submit-case'), 800)
  await expect(page.getByTestId('state-badge').first()).toBeVisible({ timeout: 60_000 })
  cue(c, 'Application submitted: case registered')
  await wait(page, 2500)
  const ref = ((await page.locator('body').innerText()).match(/LA-PILOT-MC-\d{4}-\d+/) ?? [''])[0]
  expect(ref, 'case reference shown to the applicant').not.toBe('')
  return ref
}

/** Off camera: the authorised officer confirms the fee (no screen exists) and the review is prepared. */
async function toInspection(browser: Browser, ref: string) {
  const H = (e: string) => ({ Authorization: `Bearer dev:${e}` })
  const ctx = await browser.newContext() // not recorded
  const page = await ctx.newPage()
  const api = ctx.request
  let id = ''
  for (let i = 0; i < 20 && !id; i++) {
    const list = (await (await api.get('/api/v1/cases', { headers: H('la.auth@example.lk') })).json()) as { id: string; case_ref?: string; state: string }[]
    const mine = list.find((x) => x.case_ref === ref)
    if (mine?.state === 'REGISTERED') id = mine.id
    else await page.waitForTimeout(3000)
  }
  expect(id, 'case registered').not.toBe('')
  expect((await api.post(`/api/v1/cases/${id}/fee-confirmation`, { headers: H('la.auth@example.lk') })).status()).toBe(200)
  let status = 0
  for (let i = 0; i < 60 && status !== 200; i++) {
    await page.waitForTimeout(4000)
    status = (await api.get(`/api/v1/cases/${id}/document-review`, { headers: H('la.tech@example.lk') })).status()
  }
  expect(status, 'review prepared').toBe(200)
  await ctx.close()
}

async function officerOpens(c: Clip, ref: string) {
  const { page } = c
  cue(c, 'Technical officer signs in')
  await login(page, 'la.tech@example.lk')
  cue(c, `Opens the case ${ref} from the inspection queue`)
  await click(page.getByTestId('queue-item').filter({ hasText: ref }), 1500)
  await expect(page.getByTestId('document-review')).toBeVisible({ timeout: 20_000 })
  await wait(page, 1500)
  cue(c, 'Document and regulation review: answers prepared by the system')
  await show(page.getByTestId('review-counts'))
  await wait(page, 3000)
}
const row = (page: Page, id: string) => page.getByTestId(`review-row-${id}`)
async function evidence(c: Clip, id: string, label: string, hold = 3500) {
  cue(c, label)
  await show(row(c.page, id))
  await click(row(c.page, id).locator('summary'), 400)
  await show(row(c.page, id))
  await wait(c.page, hold)
}
async function recordFindings(c: Clip, outcome: 'PASSED' | 'ISSUES_FOUND', notes: string, ref: string) {
  const { page } = c
  const form = page.getByTestId('findings-form')
  cue(c, 'Inspection checklist and outcome')
  for (const box of await form.locator('ul input[type=checkbox]').all()) await click(box, 250)
  await show(form.locator('select'))
  await form.locator('select').selectOption(outcome)
  await wait(page, 700)
  await type(form.locator('textarea'), notes, 18)
  await wait(page, 1200)
  cue(c, 'Records the findings')
  await click(form.getByRole('button').last(), 800)
  await expect(page.getByTestId('queue-item').filter({ hasText: ref })).toHaveCount(0, { timeout: 30_000 })
  cue(c, 'Saved: the case leaves the inspection queue; answers are kept read-only')
  await show(page.getByTestId('document-review'))
  await wait(page, 3000)
}

test.describe.configure({ mode: 'serial' })
test.skip(!process.env.RECORD_DEMO && !ONLY, 'set RECORD_DEMO=1 to record the demo clips')
test.beforeAll(() => fs.mkdirSync(OUT, { recursive: true }))
test.afterAll(() => {
  if (!sheet.length) return
  const mm = (s: number) => `${String(Math.floor(s / 60)).padStart(2, '0')}:${(s % 60).toFixed(1).padStart(4, '0')}`
  const file = path.join(OUT, `cue-sheet${ONLY ? `-${ONLY}` : ''}.md`)
  const body = sheet
    .map((c) => `## ${c.file}\n\n${c.title}. Length ${mm(c.seconds)}.\n\n| Time | On screen |\n|---|---|\n${c.cues.map(([s, l]) => `| ${mm(s)} | ${l} |`).join('\n')}\n`)
    .join('\n')
  fs.writeFileSync(file, `# Demo recordings: cue sheet\n\nTimes are from the start of each clip. Recorded ${new Date().toISOString().slice(0, 16).replace('T', ' ')} UTC.\n\n${body}`)
})

test('positive: clean application, approved through inspection', async ({ browser }) => {
  test.skip(!!ONLY && ONLY !== 'positive')
  test.setTimeout(900_000)
  const a = await startClip(browser, '01-positive-applicant', 'Positive demo, part 1: the applicant submits a clean application')
  const ref = await applicantJourney(a, {
    deed: POS('deed_1842_clean.pdf'), survey: POS('survey_plan_4821_lot07.jpg'), nic: POS('nic_kasun_fernando.png'),
    drawing: POS('architectural_drawing_single_storey.pdf'), front: '4', rear: '3',
  })
  await endClip(a)
  await toInspection(browser, ref)

  const o = await startClip(browser, '02-positive-officer', 'Positive demo, part 2: the technical officer reviews and passes the inspection')
  await officerOpens(o, ref)
  await evidence(o, 'Q-DEED-NUMBER', 'Deed number: document matches the declared value, with the quoted excerpt')
  await evidence(o, 'Q-LAND-EXTENT', 'Land extent: read from the survey plan and compared with the form')
  await evidence(o, 'Q-SETBACKS', 'Setbacks: required and proposed values from the RuleSet')
  cue(o, 'Officer agrees with the answers')
  for (const id of ['Q-DEED-NUMBER', 'Q-LAND-EXTENT', 'Q-SETBACKS']) await click(row(o.page, id).getByLabel(/Agree|Checked: satisfactory/), 300)
  await recordFindings(o, 'PASSED', 'Boundary pegs, access road and neighbouring structures checked on site. No issues.', ref)
  await endClip(o)
})

test('checks: validation, unreadable and conflicting documents on the form', async ({ browser }) => {
  test.skip(!!ONLY && ONLY !== 'checks')
  test.setTimeout(600_000)
  const c = await startClip(browser, '03-negative-form-checks', 'Negative demo, part 1: what the form catches before anything is submitted')
  const { page } = c
  cue(c, 'Applicant signs in and opens a new application')
  await login(page, 'applicant@example.lk')
  await click(page.getByTestId('new-application'), 1200)

  cue(c, 'Review with nothing filled in: required fields are highlighted')
  await click(page.getByTestId('review-application'), 1800)
  await wait(page, 2500)
  await page.mouse.wheel(0, 900)
  await wait(page, 2500)

  cue(c, 'Invalid NIC number format is rejected')
  await type(field(page, 'nic'), '12345')
  await click(page.getByTestId('review-application'), 1200)
  await show(field(page, 'nic'))
  await wait(page, 3000)
  await field(page, 'nic').fill('')

  cue(c, 'Unreadable identity card: fields are left empty and marked for manual entry')
  await upload(page, 'nicScan', NEG('nic_unreadable.png'))
  await show(field(page, 'fullName'))
  await wait(page, 4000)

  cue(c, 'Identity card that differs from what was typed: the conflict is flagged, nothing is overwritten')
  await type(field(page, 'fullName'), 'KASUN FERNANDO')
  await upload(page, 'nicScan', NEG('nic_different_person.png'))
  await show(field(page, 'fullName'))
  await wait(page, 4500)

  cue(c, 'Unsupported file type: the applicant is told to enter the details by hand')
  await upload(page, 'deed', NEG('unsupported_type.dwg'))
  await show(page.getByTestId('ocr-status-deed'))
  await wait(page, 4000)

  cue(c, 'Unreadable deed scan: nothing is guessed')
  await upload(page, 'deed', NEG('deed_1842_unreadable_scan.pdf'))
  await show(field(page, 'deedNo'))
  await wait(page, 4000)

  cue(c, 'Deed and survey plan that disagree: the second document is flagged against the first')
  await upload(page, 'deed', POS('deed_1842_clean.pdf'))
  await click(radio(page, 'subdiv', 'No'))
  await upload(page, 'surveyPlan', NEG('survey_plan_4821_wrong_lot.jpg'))
  await show(field(page, 'lotNo'))
  await wait(page, 5000)
  await endClip(c)
})

test('negative: application with problems, caught at the officer review', async ({ browser }) => {
  test.skip(!!ONLY && ONLY !== 'negative')
  test.setTimeout(900_000)
  const a = await startClip(browser, '04-negative-applicant', 'Negative demo, part 2: the applicant submits an application with problems')
  const ref = await applicantJourney(a, {
    deed: NEG('deed_1842_mortgaged.pdf'), survey: NEG('survey_plan_4821_no_road_access.jpg'), nic: POS('nic_kasun_fernando.png'),
    drawing: NEG('architectural_drawing_setback_violation.pdf'), front: '1', rear: '0.5',
  })
  await endClip(a)
  await toInspection(browser, ref)

  const o = await startClip(browser, '05-negative-officer', 'Negative demo, part 3: the technical officer sees the failures with their evidence')
  await officerOpens(o, ref)
  await evidence(o, 'Q-DEED-ENCUMBRANCE', 'Deed is mortgaged: fails, quoting the mortgage clause from the deed', 5000)
  await evidence(o, 'Q-ROAD-ACCESS', 'Survey plan shows no road access: fails', 4500)
  await evidence(o, 'Q-SETBACKS', 'Setbacks below the zone minimum: fails with required and proposed values', 5000)
  cue(o, 'Officer overrides one answer: a reason is required')
  await click(row(o.page, 'Q-ROAD-ACCESS').getByLabel(/Override|Checked: not satisfactory/), 1500)
  await type(o.page.getByTestId('review-note-Q-ROAD-ACCESS'), 'Right of way over Lot 6 confirmed on site.', 22)
  await wait(o.page, 1500)
  await click(row(o.page, 'Q-DEED-ENCUMBRANCE').getByLabel(/Agree|Checked: satisfactory/), 600)
  await recordFindings(o, 'ISSUES_FOUND', 'Deed is mortgaged and the front and rear setbacks are below the zone minimum.', ref)
  await endClip(o)
})
