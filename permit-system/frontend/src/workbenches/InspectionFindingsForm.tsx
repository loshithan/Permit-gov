import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { endpoints } from '../api/endpoints'
import { newIdempotencyKey } from '../api/client'
import type { Deviation, InspectionFindingsRequest, InspectionItem, QuestionReview } from '../api/types'
import { enumLabel } from '../shared/format'
import { ErrorBanner, InfoBanner } from '../shared/ui'
import FileInput from '../shared/FileInput'

export interface ChecklistRow {
  id: string
  label: string
}

function str(v: unknown): string | undefined {
  return typeof v === 'string' && v ? v : undefined
}

/** The Inspection Agent's checklist_template is free-form JSON: accept arrays, {items: [...]} or key maps. */
export function normalizeChecklist(tpl: unknown): ChecklistRow[] {
  if (!tpl) return []
  if (Array.isArray(tpl)) {
    return tpl.map((item, i) => {
      if (typeof item === 'string') return { id: item, label: item }
      const o = (item ?? {}) as Record<string, unknown>
      const id = str(o.id) ?? str(o.key) ?? str(o.rule_id) ?? String(i)
      return { id, label: str(o.label) ?? str(o.description) ?? str(o.title) ?? str(o.item) ?? id }
    })
  }
  if (typeof tpl === 'object') {
    const o = tpl as Record<string, unknown>
    if (Array.isArray(o.items)) return normalizeChecklist(o.items)
    return Object.entries(o).map(([k, v]) => ({
      id: k,
      label: typeof v === 'string' ? v : str((v as Record<string, unknown> | null)?.label) ?? k,
    }))
  }
  return []
}

interface Props {
  caseId: string
  inspection: InspectionItem
  /** Outcomes the officer may record. */
  outcomes: InspectionFindingsRequest['outcome'][]
  /** Document type for uploaded photos. */
  photoDocType: string
  allowDeviations?: boolean
  /** Officer's confirm / override of the document & regulation review, recorded with the findings. */
  questionReviews?: QuestionReview[]
  /** False while an override is missing its reason. */
  questionReviewsValid?: boolean
  onDone: () => void
}

export default function InspectionFindingsForm({ caseId, inspection, outcomes, photoDocType, allowDeviations, questionReviews, questionReviewsValid = true, onDone }: Props) {
  const { t } = useTranslation()
  const rows = normalizeChecklist(inspection.checklist_template)
  const [checked, setChecked] = useState<Record<string, boolean>>({})
  const [measurements, setMeasurements] = useState<Record<string, string>>({})
  const [outcome, setOutcome] = useState<InspectionFindingsRequest['outcome'] | ''>('')
  const [notes, setNotes] = useState('')
  const [photos, setPhotos] = useState<File[]>([])
  const [deviations, setDeviations] = useState<Deviation[]>([])
  const [dev, setDev] = useState<Deviation>({ clause: '', expected: '', observed: '', severity: 'MINOR' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [done, setDone] = useState(false)
  const keyRef = useRef(newIdempotencyKey())

  const canSubmit = !busy && questionReviewsValid && !!outcome && notes.trim().length > 0 && (outcome !== 'DEVIATIONS_FOUND' || deviations.length > 0)

  const submit = async () => {
    if (!outcome) return
    setBusy(true)
    setError(null)
    try {
      const photo_document_ids: string[] = []
      for (const f of photos) {
        const d = await endpoints.uploadDocument(caseId, photoDocType, f)
        photo_document_ids.push(d.id)
      }
      const checklist_results: Record<string, unknown> = {}
      for (const r of rows) checklist_results[r.id] = { checked: !!checked[r.id], measurement: measurements[r.id] ?? '' }
      await endpoints.findings(caseId, inspection.id, {
        outcome,
        checklist_results,
        photo_document_ids,
        deviations: allowDeviations ? deviations : undefined,
        question_reviews: questionReviews?.length ? questionReviews : undefined,
        notes: notes.trim(),
        idempotency_key: keyRef.current,
      })
      setDone(true)
      onDone()
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  if (done) return <InfoBanner>{t('inspection.recorded')}</InfoBanner>

  return (
    <section className="card space-y-4" data-testid="findings-form">
      <h3 className="font-semibold">{t('inspection.checklist')}</h3>
      {rows.length === 0 && <p className="text-sm text-slate-500">{t('inspection.noChecklist')}</p>}
      <ul className="space-y-2">
        {rows.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center gap-3 text-sm">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={!!checked[r.id]} onChange={(e) => setChecked({ ...checked, [r.id]: e.target.checked })} />
              {r.label}
            </label>
            <input
              className="input max-w-48"
              aria-label={t('inspection.measurement')}
              placeholder={t('inspection.measurement')}
              value={measurements[r.id] ?? ''}
              onChange={(e) => setMeasurements({ ...measurements, [r.id]: e.target.value })}
            />
          </li>
        ))}
      </ul>

      <div>
        <label className="label">{t('inspection.photos')}</label>
        <FileInput onFile={(f) => f && setPhotos([...photos, f])} accept="image/*" />
        <ul className="mt-1 text-xs text-slate-600">
          {photos.map((p, i) => (
            <li key={i}>{p.name}</li>
          ))}
        </ul>
      </div>

      {allowDeviations && (
        <fieldset className="space-y-2">
          <legend className="label">{t('decision.deviations')}</legend>
          <ul className="list-disc pl-5 text-sm">
            {deviations.map((d, i) => (
              <li key={i}>
                {d.clause}: {d.expected} → {d.observed} ({enumLabel(t, 'severity', d.severity)})
              </li>
            ))}
          </ul>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
            <input className="input" aria-label={t('decision.devClause')} placeholder={t('decision.devClause')} value={dev.clause} onChange={(e) => setDev({ ...dev, clause: e.target.value })} />
            <input className="input" aria-label={t('decision.devExpected')} placeholder={t('decision.devExpected')} value={dev.expected} onChange={(e) => setDev({ ...dev, expected: e.target.value })} />
            <input className="input" aria-label={t('decision.devObserved')} placeholder={t('decision.devObserved')} value={dev.observed} onChange={(e) => setDev({ ...dev, observed: e.target.value })} />
            <select className="input" aria-label={t('decision.devSeverity')} value={dev.severity} onChange={(e) => setDev({ ...dev, severity: e.target.value as Deviation['severity'] })}>
              <option value="MINOR">{t('severity.MINOR')}</option>
              <option value="MAJOR">{t('severity.MAJOR')}</option>
            </select>
            <button
              type="button"
              className="btn"
              onClick={() => {
                if (!dev.clause.trim() || !dev.observed.trim()) return
                setDeviations([...deviations, dev])
                setDev({ clause: '', expected: '', observed: '', severity: 'MINOR' })
              }}
            >
              {t('decision.addDeviation')}
            </button>
          </div>
        </fieldset>
      )}

      <div>
        <label className="label" htmlFor="findings-outcome">
          {t('inspection.outcome')}
        </label>
        <select id="findings-outcome" className="input max-w-xs" value={outcome} onChange={(e) => setOutcome(e.target.value as typeof outcome)}>
          <option value="">{t('common.select')}</option>
          {outcomes.map((o) => (
            <option key={o} value={o}>
              {enumLabel(t, 'inspectionOutcome', o)}
            </option>
          ))}
        </select>
      </div>
      <div>
        <label className="label" htmlFor="findings-notes">
          {t('inspection.notes')}
        </label>
        <textarea id="findings-notes" className="input min-h-20" value={notes} onChange={(e) => setNotes(e.target.value)} />
      </div>
      <ErrorBanner error={error} />
      <button type="button" className="btn btn-primary" disabled={!canSubmit} onClick={() => void submit()} data-testid="submit-findings">
        {t('inspection.submit')}
      </button>
    </section>
  )
}
