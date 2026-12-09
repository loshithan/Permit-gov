import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { endpoints } from '../api/endpoints'
import type { CaseDetail, ClearanceItem, ManualClearanceResponseRequest } from '../api/types'
import { enumLabel } from '../shared/format'
import { ErrorBanner, Field, InfoBanner } from '../shared/ui'
import FileInput from '../shared/FileInput'
import DecisionWorkbench from './DecisionWorkbench'

/** Permit Decision & Clearances Console (LA Authorised Officer). */
export default function LaAuthorisedWorkbench() {
  const { t } = useTranslation()
  return (
    <DecisionWorkbench
      title={t('authorised.title')}
      gateStates={['DECISION_PENDING', 'RENEWAL_REQUESTED', 'AWAITING_CLEARANCES', 'APPEAL']}
      renderExtras={(detail, reload) => <ClearancesPanel detail={detail} reload={reload} />}
    />
  )
}

function ClearancesPanel({ detail, reload }: { detail: CaseDetail; reload: () => Promise<unknown> }) {
  const { t } = useTranslation()
  const clearances = detail.clearances ?? []
  if (clearances.length === 0) return null
  return (
    <section className="card space-y-3" data-testid="clearances-panel">
      <h3 className="font-semibold">{t('authorised.clearances')}</h3>
      <ul className="space-y-3">
        {clearances.map((c) => (
          <li key={c.id} className="rounded border border-slate-200 p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <strong>{c.agency_code}</strong>
              <span className="badge bg-slate-100 text-slate-700">{enumLabel(t, 'clearanceStatus', c.status)}</span>
              {c.conditions_text && <span className="text-slate-600">{c.conditions_text}</span>}
            </div>
            {(c.status === 'REQUESTED' || c.status === 'CHASED') && <ManualResponseForm caseId={detail.id} clearance={c} onDone={reload} />}
          </li>
        ))}
      </ul>
    </section>
  )
}

function ManualResponseForm({ caseId, clearance, onDone }: { caseId: string; clearance: ClearanceItem; onDone: () => Promise<unknown> }) {
  const { t } = useTranslation()
  const [status, setStatus] = useState<ManualClearanceResponseRequest['status']>('APPROVED')
  const [conditions, setConditions] = useState('')
  const [notes, setNotes] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [done, setDone] = useState(false)
  const submittedRef = useRef(false)

  const submit = async () => {
    if (!file || submittedRef.current) return
    setBusy(true)
    setError(null)
    try {
      const doc = await endpoints.uploadDocument(caseId, 'CLEARANCE_RESPONSE', file)
      await endpoints.manualClearance(caseId, clearance.id, {
        status,
        response_document_id: doc.id,
        conditions_text: conditions.trim() || null,
        recorded_by_notes: notes.trim(),
      })
      submittedRef.current = true
      setDone(true)
      await onDone()
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  if (done) return <InfoBanner>{t('authorised.clearanceRecorded')}</InfoBanner>
  return (
    <div className="mt-3 space-y-2 border-t pt-3">
      <p className="text-xs font-semibold uppercase text-slate-500">{t('authorised.manualResponse')}</p>
      <div className="grid gap-2 md:grid-cols-2">
        <Field label={t('authorised.clearanceStatus')}>
          <select className="input" value={status} onChange={(e) => setStatus(e.target.value as typeof status)}>
            {(['APPROVED', 'CONDITIONAL', 'REJECTED'] as const).map((s) => (
              <option key={s} value={s}>
                {enumLabel(t, 'clearanceStatus', s)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t('authorised.responseFile')}>
          <FileInput onFile={setFile} />
        </Field>
        <Field label={t('authorised.conditionsText')}>
          <input className="input" value={conditions} onChange={(e) => setConditions(e.target.value)} />
        </Field>
        <Field label={t('authorised.recordedNotes')}>
          <input className="input" value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
      </div>
      <ErrorBanner error={error} />
      <button type="button" className="btn" disabled={busy || !file || !notes.trim()} onClick={() => void submit()}>
        {t('authorised.recordResponse')}
      </button>
    </div>
  )
}
