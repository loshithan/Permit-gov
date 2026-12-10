import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { endpoints } from '../api/endpoints'
import { newIdempotencyKey } from '../api/client'
import type { Authority, ChecklistResponse, Lang } from '../api/types'
import { enumLabel } from '../shared/format'
import { ErrorBanner, Field, InfoBanner, Loading, useAsync } from '../shared/ui'
import FileInput from '../shared/FileInput'
import { ApplicationForm, ApplicationSummary, type AuthorityOption } from './ApplicationFormView'
import {
  buildApplicationRecord,
  buildCreateCaseRequest,
  buildDrawingMeta,
  buildUploadItems,
  feeFor,
  firstErrorId,
  initialValues,
  validate,
  type FieldError,
  type Files,
  type Values,
} from './applicationForm'
import { OCR_SOURCES, applyOcr, dropFlagsFrom, failureFlags, ocrMime, type OcrFlag, type OcrStatus } from './ocr'
const DRAWING_KINDS = ['ARCHITECTURAL', 'STRUCTURAL', 'SITE_PLAN']
const NON_LA_TYPES = ['DIVISIONAL_SECRETARIAT', 'UDA', 'CLEARANCE_AGENCY']
const STEPS = ['details', 'documents', 'drawings', 'precheck', 'submit'] as const
const FORM_KEY = 'application-form'

function authorityName(a: Authority, lang: string): string {
  const n = lang === 'si' ? a.name_si : lang === 'ta' ? a.name_ta : a.name_en
  return n || a.name_en || a.code
}

interface Props {
  /** Resume an existing DRAFT case. */
  caseId?: string
  onExit: () => void
  onSubmitted: (caseId: string) => void
}

export default function IntakeWizard({ caseId: initialCaseId, onExit, onSubmitted }: Props) {
  const { t, i18n } = useTranslation()
  const lang = (['si', 'ta', 'en'].includes(i18n.language) ? i18n.language : 'en') as Lang
  const [caseId, setCaseId] = useState<string | null>(initialCaseId ?? null)
  const [step, setStep] = useState(initialCaseId ? 1 : 0)
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  // ---- step 0: building application form ----
  const authorities = useAsync(() => endpoints.authorities(), [])
  const [values, setValues] = useState<Values>(initialValues)
  const [files, setFiles] = useState<Files>({})
  const [errors, setErrors] = useState<Record<string, FieldError>>({})
  const [phase, setPhase] = useState<'edit' | 'review'>('edit')
  const [doneKeys, setDoneKeys] = useState<string[]>([])
  const doneRef = useRef<Set<string>>(new Set())
  const paidDirty = useRef(false)
  // OCR autofill: hints per form field, progress per upload field.
  const [ocr, setOcr] = useState<Record<string, OcrFlag>>({})
  const [ocrState, setOcrState] = useState<Record<string, OcrStatus>>({})
  const ocrToken = useRef<Record<string, number>>({})
  const valuesRef = useRef(values)
  useEffect(() => {
    valuesRef.current = values
  }, [values])

  // ---- step 1: documents ----
  const [checklist, setChecklist] = useState<ChecklistResponse | null>(null)
  const [checklistError, setChecklistError] = useState<unknown>(null)
  const [uploaded, setUploaded] = useState<Record<string, string[]>>({})

  // ---- step 2: drawings ----
  const [drawingKind, setDrawingKind] = useState(DRAWING_KINDS[0])
  const [drawingFile, setDrawingFile] = useState<File | null>(null)
  const [archReg, setArchReg] = useState('')
  const [archSigned, setArchSigned] = useState(false)
  const [engReg, setEngReg] = useState('')
  const [engSigned, setEngSigned] = useState(false)
  const [metrics, setMetrics] = useState({ floor_area_sqm: '', storeys: '', height_m: '', plot_coverage_pct: '', front: '', rear: '', left: '', right: '' })
  const [drawings, setDrawings] = useState<string[]>([])

  // ---- step 3: precheck ----
  const [receiptStatus, setReceiptStatus] = useState<string | null>(null)
  const [precheckRun, setPrecheckRun] = useState(false)
  const [findings, setFindings] = useState<{ agent: string; summary: string }[]>([])
  const precheckKey = useRef(newIdempotencyKey())

  // ---- step 4: submit ----
  const [confirmed, setConfirmed] = useState(false)
  const submitKey = useRef(newIdempotencyKey())

  // Resume: pre-load already-uploaded documents.
  useEffect(() => {
    if (!initialCaseId) return
    endpoints
      .caseDetail(initialCaseId)
      .then((d) => {
        const map: Record<string, string[]> = {}
        for (const doc of d.documents ?? []) (map[doc.doc_type] ??= []).push(doc.filename ?? doc.id)
        setUploaded(map)
      })
      .catch(() => undefined)
  }, [initialCaseId])

  // The checklist is localised server-side; refetch when the language changes.
  useEffect(() => {
    if (!caseId) return
    let cancelled = false
    endpoints
      .checklist(caseId, lang)
      .then((c) => !cancelled && (setChecklist(c), setChecklistError(null)))
      .catch((e: unknown) => !cancelled && setChecklistError(e))
    return () => {
      cancelled = true
    }
  }, [caseId, lang])

  const toOption = (a: Authority): AuthorityOption => ({ id: a.id, name: authorityName(a, i18n.language) })
  const laOptions = (authorities.data ?? []).filter((a) => !NON_LA_TYPES.includes(a.institution_type)).map(toOption)
  const dsOptions = (authorities.data ?? []).filter((a) => a.institution_type === 'DIVISIONAL_SECRETARIAT').map(toOption)

  const onValue = (id: string, value: string) => {
    if (id === 'paidAmt') paidDirty.current = true
    setOcr((prev) => {
      if (!(id in prev)) return prev
      const next = { ...prev }
      delete next[id]
      return next
    })
    setValues((prev) => {
      const next = { ...prev, [id]: value }
      if (!paidDirty.current) {
        const total = feeFor(next).total
        next.paidAmt = total > 0 ? total.toFixed(2) : ''
      }
      return next
    })
    clearError(id)
  }
  const onFiles = (id: string, list: File[]) => {
    setFiles((prev) => ({ ...prev, [id]: list }))
    clearError(id)
    if (id in OCR_SOURCES) void readDocument(id, list[0])
  }

  /** Read a NIC / deed / survey plan with the OCR model and auto-fill what it is sure about. */
  const readDocument = async (fileId: string, file: File | undefined) => {
    const token = (ocrToken.current[fileId] ?? 0) + 1
    ocrToken.current[fileId] = token
    setOcr((prev) => dropFlagsFrom(prev, fileId))
    if (!file) {
      setOcrState((prev) => {
        const next = { ...prev }
        delete next[fileId]
        return next
      })
      return
    }
    const mime = ocrMime(file)
    if (!mime) {
      setOcrState((prev) => ({ ...prev, [fileId]: { phase: 'unsupported' } }))
      setOcr((prev) => ({ ...prev, ...failureFlags(fileId, valuesRef.current) }))
      return
    }
    setOcrState((prev) => ({ ...prev, [fileId]: { phase: 'reading' } }))
    try {
      const result = await endpoints.ocrExtract(OCR_SOURCES[fileId].docType, file, mime)
      if (ocrToken.current[fileId] !== token) return // a newer upload superseded this one
      const { fills, flags } = applyOcr(fileId, result, valuesRef.current)
      setValues((prev) => ({ ...prev, ...fills }))
      Object.keys(fills).forEach(clearError)
      setOcr((prev) => ({ ...dropFlagsFrom(prev, fileId), ...flags }))
      setOcrState((prev) => ({ ...prev, [fileId]: { phase: 'done', filled: Object.keys(fills).length } }))
    } catch {
      if (ocrToken.current[fileId] !== token) return
      setOcr((prev) => ({ ...dropFlagsFrom(prev, fileId), ...failureFlags(fileId, valuesRef.current) }))
      setOcrState((prev) => ({ ...prev, [fileId]: { phase: 'failed' } }))
    }
  }
  const clearError = (id: string) =>
    setErrors((prev) => {
      if (!(id in prev)) return prev
      const next = { ...prev }
      delete next[id]
      return next
    })

  const reviewApplication = () => {
    const errs = validate(values, files)
    setErrors(errs)
    const first = firstErrorId(errs)
    if (first) {
      requestAnimationFrame(() => {
        const el = document.querySelector<HTMLElement>(`[data-field="${first}"]`)
        el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
        el?.querySelector<HTMLElement>('input,select,textarea')?.focus({ preventScroll: true })
      })
      return
    }
    setPhase('review')
    window.scrollTo({ top: 0 })
  }

  const run = async (fn: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await fn()
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  const uploadItems = buildUploadItems(values, files)
  const markDone = (key: string) => {
    doneRef.current.add(key)
    setDoneKeys(Array.from(doneRef.current))
  }

  /** Create the draft (once) and file the application record, documents and drawings. Safe to retry after a failure. */
  const saveDraft = () =>
    run(async () => {
      let id = caseId
      if (!id) {
        id = (await endpoints.createCase(buildCreateCaseRequest(values, lang))).id
        setCaseId(id)
      }
      // Hand the professional sign-off and declared measurements on to the later steps.
      setArchReg(values.qpReg.trim())
      setArchSigned(values.qpSigned === 'true')
      setEngReg(values.seName.trim() ? values.seReg.trim() : '')
      setEngSigned(values.seName.trim() ? values.seSigned === 'true' : false)
      setMetrics({
        floor_area_sqm: values.floorArea, storeys: values.floors, height_m: values.height, plot_coverage_pct: values.plotCov,
        front: values.bdFront, rear: values.bdRear, left: values.bdLeft, right: values.bdRight,
      })

      if (!doneRef.current.has(FORM_KEY)) {
        const record = new File([JSON.stringify(buildApplicationRecord(values, files, ocr), null, 2)], 'application-form.json', { type: 'application/json' })
        await endpoints.uploadDocument(id, 'APPLICATION_FORM', record)
        setUploaded((u) => ({ ...u, APPLICATION_FORM: [...(u.APPLICATION_FORM ?? []), record.name] }))
        markDone(FORM_KEY)
      }
      for (const it of uploadItems) {
        if (doneRef.current.has(it.key)) continue
        if (it.kind === 'drawing') {
          await endpoints.uploadDrawing(id, it.file, buildDrawingMeta(values, it.drawingKind as string))
          setDrawings((d) => [...d, `${enumLabel(t, 'drawingKind', it.drawingKind)}: ${it.file.name}`])
        } else {
          await endpoints.uploadDocument(id, it.docType as string, it.file)
          setUploaded((u) => ({ ...u, [it.docType as string]: [...(u[it.docType as string] ?? []), it.file.name] }))
        }
        markDone(it.key)
      }
      setStep(1)
    })

  const uploadDoc = (docType: string, file: File | null) => {
    if (!file || !caseId) return
    void run(async () => {
      await endpoints.uploadDocument(caseId, docType, file)
      setUploaded((u) => ({ ...u, [docType]: [...(u[docType] ?? []), file.name] }))
    })
  }

  const num = (s: string) => (s.trim() === '' ? null : Number(s))
  const signatureOk = !!archReg.trim() && archSigned
  const uploadDrawing = () =>
    run(async () => {
      if (!caseId || !drawingFile) return
      await endpoints.uploadDrawing(caseId, drawingFile, {
        drawing_kind: drawingKind,
        architect_reg_no: archReg.trim(),
        architect_signed: archSigned,
        engineer_reg_no: engReg.trim() || null,
        engineer_signed: engSigned,
        declared_metrics: {
          floor_area_sqm: num(metrics.floor_area_sqm),
          storeys: num(metrics.storeys),
          height_m: num(metrics.height_m),
          plot_coverage_pct: num(metrics.plot_coverage_pct),
          setbacks_m: { front: num(metrics.front), rear: num(metrics.rear), left: num(metrics.left), right: num(metrics.right) },
        },
      })
      setDrawings((d) => [...d, `${enumLabel(t, 'drawingKind', drawingKind)}: ${drawingFile.name}`])
      setDrawingFile(null)
    })

  const runPrecheck = () =>
    run(async () => {
      if (!caseId) return
      const r = await endpoints.runPrecheck(caseId, precheckKey.current)
      setReceiptStatus(r.status ?? 'QUEUED')
      setPrecheckRun(true)
    })

  const refreshFindings = () =>
    run(async () => {
      if (!caseId) return
      const d = await endpoints.caseDetail(caseId)
      setFindings(
        (d.timeline ?? [])
          .filter((e) => e.agent_name)
          .map((e) => ({ agent: e.agent_name as string, summary: e.summary ?? e.recommendation ?? '' })),
      )
    })

  const mandatoryMissing = (checklist?.items ?? []).filter((i) => i.mandatory && !uploaded[i.doc_type]?.length)
  const hasDrawing = drawings.length > 0
  const gateOk = confirmed && signatureOk && hasDrawing && precheckRun && mandatoryMissing.length === 0 && (!engReg.trim() || engSigned)

  const submit = () =>
    run(async () => {
      if (!caseId) return
      await endpoints.submit(caseId, {
        applicant_confirmed: true,
        architect_reg_no: archReg.trim(),
        architect_signed: true,
        engineer_reg_no: engReg.trim() || null,
        engineer_signed: engSigned,
        idempotency_key: submitKey.current,
      })
      onSubmitted(caseId)
    })

  return (
    <div className="space-y-4" data-testid="intake-wizard">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">{t('intake.title')}</h1>
        <button type="button" className="btn" onClick={onExit}>
          {t('common.back')}
        </button>
      </div>

      <ol className="flex flex-wrap gap-2 text-sm">
        {STEPS.map((s, i) => (
          <li key={s}>
            <button
              type="button"
              disabled={i > 0 && !caseId}
              onClick={() => setStep(i)}
              aria-current={step === i ? 'step' : undefined}
              className={`rounded-full border px-3 py-1 ${step === i ? 'border-blue-700 bg-blue-700 text-white' : 'border-slate-300 bg-white disabled:opacity-50'}`}
            >
              {i + 1}. {t(`intake.step.${s}`)}
            </button>
          </li>
        ))}
      </ol>

      <ErrorBanner error={error} />

      {step === 0 && (
        <section className="space-y-4" data-testid="step-details">
          {authorities.loading && <Loading />}
          {!caseId && phase === 'edit' && (
            <>
              {Object.keys(errors).length > 0 && (
                <ErrorBanner error={t('intake.form.errorsBanner', { count: Object.keys(errors).length })} />
              )}
              <ApplicationForm values={values} files={files} errors={errors} laOptions={laOptions} dsOptions={dsOptions} ocr={ocr} ocrState={ocrState} onValue={onValue} onFiles={onFiles} />
              <div className="flex justify-end">
                <button type="button" className="btn btn-primary" onClick={reviewApplication} data-testid="review-application">
                  {t('intake.form.review')}
                </button>
              </div>
            </>
          )}
          {(caseId || phase === 'review') && (
            <>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h2 className="font-semibold">{t('intake.form.summaryTitle')}</h2>
                  <p className="text-sm text-slate-600">{t('intake.form.summaryNote')}</p>
                </div>
                <div className="flex flex-wrap gap-2 print:hidden">
                  {!caseId && (
                    <button type="button" className="btn" onClick={() => setPhase('edit')} data-testid="edit-application">
                      {t('intake.form.edit')}
                    </button>
                  )}
                  <button type="button" className="btn" onClick={() => window.print()}>
                    {t('intake.form.print')}
                  </button>
                </div>
              </div>
              <ApplicationSummary values={values} files={files} laOptions={laOptions} dsOptions={dsOptions} />
              <div className="card space-y-2 print:hidden">
                <h3 className="font-semibold">{t('intake.form.uploadProgress')}</h3>
                <ul className="space-y-1 text-sm" data-testid="upload-progress">
                  {[{ key: FORM_KEY, label: 'application-form.json' }, ...uploadItems].map((it) => (
                    <li key={it.key} className={doneKeys.includes(it.key) ? 'text-green-700' : 'text-slate-600'}>
                      <span aria-hidden>{doneKeys.includes(it.key) ? '✓' : '·'}</span> {it.label}
                    </li>
                  ))}
                </ul>
                <div className="flex items-center gap-3">
                  <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void saveDraft()} data-testid="create-case">
                    {caseId ? t('intake.form.retry') : t('intake.createDraft')}
                  </button>
                  {caseId && (
                    <button type="button" className="btn" onClick={() => setStep(1)}>
                      {t('intake.form.continue')}
                    </button>
                  )}
                  {caseId && <span className="text-sm text-green-700">{t('intake.draftCreated')}</span>}
                </div>
              </div>
            </>
          )}
        </section>
      )}

      {step === 1 && (
        <section className="card space-y-3" data-testid="step-documents">
          <h2 className="font-semibold">{t('intake.checklistTitle')}</h2>
          <ErrorBanner error={checklistError} />
          {!checklist && !checklistError && <Loading />}
          {checklist?.fee_note && (
            <p className="rounded bg-slate-50 px-3 py-2 text-sm" data-testid="fee-note">
              <strong>{t('intake.feeNote')}:</strong> {checklist.fee_note}
            </p>
          )}
          {checklist?.ruleset_version && (
            <p className="text-xs text-slate-500">
              {t('common.ruleset')} {checklist.ruleset_version}
            </p>
          )}
          <ul className="space-y-3">
            {(checklist?.items ?? []).map((item) => (
              <li key={item.doc_type} className="rounded border border-slate-200 p-3" data-testid="checklist-item">
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <strong>{enumLabel(t, 'docType', item.doc_type)}</strong>
                  <span className={`badge ${item.mandatory ? 'bg-red-100 text-red-800' : 'bg-slate-100 text-slate-700'}`}>
                    {item.mandatory ? t('intake.mandatory') : t('intake.optional')}
                  </span>
                  {uploaded[item.doc_type]?.length ? <span className="badge bg-green-100 text-green-800">{t('intake.uploaded')}</span> : null}
                </div>
                <p className="mb-2 text-sm text-slate-600">{item.description}</p>
                <FileInput disabled={busy} onFile={(f) => uploadDoc(item.doc_type, f)} testId={`upload-${item.doc_type}`} />
                {uploaded[item.doc_type]?.map((n, i) => (
                  <p key={i} className="mt-1 text-xs text-slate-600">
                    {n}
                  </p>
                ))}
              </li>
            ))}
          </ul>
        </section>
      )}

      {step === 2 && (
        <section className="card space-y-3" data-testid="step-drawings">
          <h2 className="font-semibold">{t('intake.drawingsTitle')}</h2>
          <div className="grid gap-3 md:grid-cols-2">
            <Field label={t('intake.drawingKind')} htmlFor="drawing-kind">
              <select id="drawing-kind" className="input" value={drawingKind} onChange={(e) => setDrawingKind(e.target.value)}>
                {DRAWING_KINDS.map((k) => (
                  <option key={k} value={k}>
                    {enumLabel(t, 'drawingKind', k)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label={t('intake.drawingFile')}>
              <FileInput onFile={setDrawingFile} testId="upload-drawing" />
            </Field>
            <Field label={t('intake.architectRegNo')} htmlFor="arch-reg">
              <input id="arch-reg" className="input" value={archReg} onChange={(e) => setArchReg(e.target.value)} />
            </Field>
            <label className="flex items-center gap-2 self-end text-sm">
              <input type="checkbox" checked={archSigned} onChange={(e) => setArchSigned(e.target.checked)} />
              {t('intake.architectSigned')}
            </label>
            <Field label={t('intake.engineerRegNo')} htmlFor="eng-reg">
              <input id="eng-reg" className="input" value={engReg} onChange={(e) => setEngReg(e.target.value)} />
            </Field>
            <label className="flex items-center gap-2 self-end text-sm">
              <input type="checkbox" checked={engSigned} onChange={(e) => setEngSigned(e.target.checked)} />
              {t('intake.engineerSigned')}
            </label>
          </div>
          <fieldset className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <legend className="label">{t('intake.declaredMetrics')}</legend>
            {(
              [
                ['floor_area_sqm', 'intake.metric.floorArea'],
                ['storeys', 'intake.metric.storeys'],
                ['height_m', 'intake.metric.height'],
                ['plot_coverage_pct', 'intake.metric.coverage'],
                ['front', 'intake.metric.front'],
                ['rear', 'intake.metric.rear'],
                ['left', 'intake.metric.left'],
                ['right', 'intake.metric.right'],
              ] as const
            ).map(([k, label]) => (
              <Field key={k} label={t(label)} htmlFor={`m-${k}`}>
                <input id={`m-${k}`} type="number" min="0" step="any" className="input" value={metrics[k]} onChange={(e) => setMetrics({ ...metrics, [k]: e.target.value })} />
              </Field>
            ))}
          </fieldset>
          {!signatureOk && <p className="text-xs text-amber-700">{t('intake.signatureRequired')}</p>}
          <button type="button" className="btn btn-primary" disabled={busy || !drawingFile || !signatureOk} onClick={() => void uploadDrawing()} data-testid="upload-drawing-button">
            {t('intake.uploadDrawing')}
          </button>
          <ul className="list-disc pl-5 text-sm">
            {drawings.map((d, i) => (
              <li key={i}>{d}</li>
            ))}
          </ul>
        </section>
      )}

      {step === 3 && (
        <section className="card space-y-3" data-testid="step-precheck">
          <h2 className="font-semibold">{t('intake.precheckTitle')}</h2>
          <p className="text-sm text-slate-600">{t('intake.precheckHelp')}</p>
          <div className="flex gap-2">
            <button type="button" className="btn btn-primary" disabled={busy || precheckRun} onClick={() => void runPrecheck()} data-testid="run-precheck">
              {t('intake.runPrecheck')}
            </button>
            {precheckRun && (
              <button type="button" className="btn" disabled={busy} onClick={() => void refreshFindings()}>
                {t('intake.refreshFindings')}
              </button>
            )}
          </div>
          {receiptStatus && <InfoBanner>{t('intake.precheckQueued', { status: receiptStatus })}</InfoBanner>}
          <ul className="space-y-1 text-sm" data-testid="precheck-findings">
            {findings.map((f, i) => (
              <li key={i} className="rounded border border-slate-200 px-2 py-1">
                <strong>{f.agent}</strong> {f.summary}
              </li>
            ))}
          </ul>
        </section>
      )}

      {step === 4 && (
        <section className="card space-y-3" data-testid="step-submit">
          <h2 className="font-semibold">{t('intake.submitTitle')}</h2>
          <ul className="space-y-1 text-sm">
            <GateItem ok={mandatoryMissing.length === 0} label={t('intake.gate.documents')} />
            <GateItem ok={hasDrawing} label={t('intake.gate.drawing')} />
            <GateItem ok={signatureOk} label={t('intake.gate.signature')} />
            <GateItem ok={precheckRun} label={t('intake.gate.precheck')} />
          </ul>
          <p className="text-sm text-slate-600">
            {t('intake.professional')}: {archReg || '—'}
            {engReg && ` / ${engReg}`}
          </p>
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} data-testid="applicant-confirm" />
            {t('intake.confirmStatement')}
          </label>
          <button type="button" className="btn btn-primary" disabled={!gateOk || busy} onClick={() => void submit()} data-testid="submit-case">
            {t('intake.submit')}
          </button>
        </section>
      )}

      <div className="flex justify-between">
        <button type="button" className="btn" disabled={step === 0} onClick={() => setStep(step - 1)}>
          {t('common.previous')}
        </button>
        <button type="button" className="btn" disabled={step === STEPS.length - 1 || !caseId} onClick={() => setStep(step + 1)}>
          {t('common.next')}
        </button>
      </div>
    </div>
  )
}

function GateItem({ ok, label }: { ok: boolean; label: string }) {
  return (
    <li className={ok ? 'text-green-700' : 'text-red-700'}>
      <span aria-hidden>{ok ? '✓' : '✗'}</span> {label}
    </li>
  )
}
