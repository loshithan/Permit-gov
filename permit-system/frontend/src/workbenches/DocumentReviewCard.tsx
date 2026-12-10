import { useTranslation } from 'react-i18next'
import type { DocumentReview, QuestionReview, ReviewQuestion, ReviewStatus } from '../api/types'
import { enumLabel, formatPercent } from '../shared/format'

export type ReviewDraft = Record<string, { agrees: boolean; note: string }>

export const MIN_OVERRIDE_NOTE = 10

/** Officer responses ready to send; an override without a long-enough note makes the set invalid. */
export function toQuestionReviews(draft: ReviewDraft): { reviews: QuestionReview[]; valid: boolean } {
  const reviews = Object.entries(draft).map(([question_id, r]) => ({ question_id, agrees: r.agrees, note: r.note.trim() }))
  return { reviews, valid: reviews.every((r) => r.agrees || r.note.length >= MIN_OVERRIDE_NOTE) }
}

const CHIP: Record<ReviewStatus, string> = {
  PASS: 'bg-green-100 text-green-800',
  FAIL: 'bg-red-100 text-red-800',
  NEEDS_OFFICER: 'bg-amber-100 text-amber-900',
}

const show = (v: unknown) => (v === null || v === undefined || v === '' ? '—' : typeof v === 'object' ? JSON.stringify(v) : String(v))

interface Props {
  review: DocumentReview
  /** Editable responses while the inspection is open; omit to show the saved responses read-only. */
  draft?: ReviewDraft
  onChange?: (draft: ReviewDraft) => void
}

/**
 * Advisory answers to the officer's review questions, each with its evidence: the excerpt from the
 * applicant's documents, the RuleSet finding, and cited regulation passages. The officer confirms or overrides.
 */
export default function DocumentReviewCard({ review, draft, onChange }: Props) {
  const { t, i18n } = useTranslation()
  const editable = !!draft && !!onChange
  const saved = Object.fromEntries(review.officer_reviews.map((r) => [r.question_id, r]))
  const counts = review.counts ?? {}

  const set = (id: string, patch: Partial<{ agrees: boolean; note: string }>) => {
    if (!draft || !onChange) return
    const current = draft[id] ?? { agrees: true, note: '' }
    onChange({ ...draft, [id]: { ...current, ...patch } })
  }

  return (
    <section className="card space-y-3" data-testid="document-review">
      <div>
        <h3 className="font-semibold">{t('review.title')}</h3>
        <p className="text-xs text-slate-600">{t('review.advisory')}</p>
        <p className="mt-1 text-sm" data-testid="review-counts">
          {t('review.counts', { pass: counts.PASS ?? 0, fail: counts.FAIL ?? 0, needs: counts.NEEDS_OFFICER ?? 0 })}
        </p>
        {review.question_source === 'default' && <p className="text-xs text-amber-800">{t('review.defaultSet')}</p>}
      </div>

      <ul className="space-y-3">
        {review.questions.map((q) => (
          <QuestionRow
            key={q.question_id}
            q={q}
            lang={i18n.language}
            response={editable ? draft[q.question_id] : saved[q.question_id]}
            editable={editable}
            onSet={(patch) => set(q.question_id, patch)}
          />
        ))}
      </ul>
    </section>
  )
}

function QuestionRow({
  q,
  lang,
  response,
  editable,
  onSet,
}: {
  q: ReviewQuestion
  lang: string
  response?: { agrees: boolean; note: string }
  editable: boolean
  onSet: (patch: Partial<{ agrees: boolean; note: string }>) => void
}) {
  const { t } = useTranslation()
  const needs = q.status === 'NEEDS_OFFICER'
  const reg = q.regulation_evidence
  const noteMissing = !!response && !response.agrees && response.note.trim().length < MIN_OVERRIDE_NOTE
  const name = `review-${q.question_id}`

  return (
    <li
      data-testid={`review-row-${q.question_id}`}
      className={`rounded border p-3 text-sm ${needs ? 'border-amber-300 bg-amber-50' : q.status === 'FAIL' ? 'border-red-200' : 'border-slate-200'}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <p className="font-medium">{q.text[lang] ?? q.text.en}</p>
        <span className={`badge ${CHIP[q.status]}`} data-testid={`review-status-${q.question_id}`}>
          {t(`review.status.${q.status}`)}
        </span>
      </div>
      <p className="mt-1 text-slate-700">
        {t(`review.reason.${q.reason}`, { defaultValue: q.reason })}
        {q.answer != null && (
          <>
            {' · '}
            {t('review.documentShows')}: <strong>{q.answer}</strong>
          </>
        )}
        {q.expected != null && (
          <>
            {' · '}
            {t(q.check === 'yes_no' ? 'review.expected' : 'review.declared')}: <strong>{q.expected}</strong>
          </>
        )}
        {q.confidence > 0 && <span className="text-slate-500"> · {t('review.confidence', { pct: formatPercent(q.confidence) })}</span>}
      </p>

      <details className="mt-2">
        <summary className="cursor-pointer text-xs font-semibold text-blue-800">{t('review.evidence')}</summary>
        <div className="mt-2 space-y-2 text-xs">
          {q.document_evidence.length > 0 && (
            <div>
              <p className="font-semibold">{t('review.fromDocuments')}</p>
              <ul className="list-disc pl-5">
                {q.document_evidence.map((e, i) => (
                  <li key={i}>
                    {enumLabel(t, 'docType', e.doc_type)}
                    {e.page != null && ` · ${t('review.page', { page: e.page })}`}
                    {e.excerpt && <q className="ml-1 italic text-slate-700">{e.excerpt}</q>}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {q.rule_evidence.length > 0 && (
            <div>
              <p className="font-semibold">{t('review.fromRules')}</p>
              <ul className="list-disc pl-5">
                {q.rule_evidence.map((r, i) => (
                  <li key={i}>
                    <code>{show(r.rule_id)}</code> ({show(r.clause)}): {t('review.required')} {show(r.required_value)}, {t('review.proposed')}{' '}
                    {show(r.proposed_value)} — <strong>{show(r.status)}</strong>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {reg && (
            <div data-testid={`review-regulations-${q.question_id}`}>
              <p className="font-semibold">{t('review.fromRegulations')}</p>
              {reg.passages.length === 0 ? (
                <p className="text-slate-600">
                  {t(reg.reason === 'NOT_CONFIGURED' ? 'review.regNotConfigured' : reg.reason === 'UNAVAILABLE' ? 'review.regUnavailable' : 'review.regNone')}
                </p>
              ) : (
                <>
                  {reg.insufficient_evidence && <p className="font-semibold text-amber-800">{t('review.regInsufficient')}</p>}
                  <ul className="space-y-1">
                    {reg.passages.map((p, i) => (
                      <li key={i} className="rounded bg-slate-50 p-2">
                        <span className="font-medium">
                          {p.document_title}
                          {p.section_number && ` § ${p.section_number}`}
                          {p.page_number != null && ` · ${t('review.page', { page: p.page_number })}`}
                        </span>{' '}
                        <span className={`badge ${p.verification_status === 'verified' && !p.needs_review ? 'bg-green-100 text-green-800' : 'bg-amber-100 text-amber-900'}`}>
                          {t(p.verification_status === 'verified' && !p.needs_review ? 'review.verified' : 'review.unverified')}
                        </span>
                        {p.source_url && (
                          <a className="ml-2 text-blue-700 underline" href={p.source_url} target="_blank" rel="noreferrer">
                            {t('review.source')}
                          </a>
                        )}
                        <p className="mt-1 text-slate-700">{p.text}</p>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </div>
          )}
          {q.document_evidence.length === 0 && q.rule_evidence.length === 0 && !reg && <p className="text-slate-600">{t('review.noEvidence')}</p>}
        </div>
      </details>

      {editable ? (
        <div className="mt-2 flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-1">
            <input type="radio" name={name} checked={response?.agrees === true} onChange={() => onSet({ agrees: true })} />
            {t(needs ? 'review.checkedOk' : 'review.agree')}
          </label>
          <label className="flex items-center gap-1">
            <input type="radio" name={name} checked={response?.agrees === false} onChange={() => onSet({ agrees: false })} />
            {t(needs ? 'review.checkedNotOk' : 'review.override')}
          </label>
          {response && (
            <input
              className={`input max-w-md flex-1 ${noteMissing ? '!border-red-600 bg-red-50' : ''}`}
              aria-label={t('review.note')}
              placeholder={t(response.agrees ? 'review.noteOptional' : 'review.noteRequired')}
              value={response.note}
              onChange={(e) => onSet({ note: e.target.value })}
              data-testid={`review-note-${q.question_id}`}
            />
          )}
        </div>
      ) : (
        response && (
          <p className="mt-2 text-xs text-slate-700" data-testid={`review-saved-${q.question_id}`}>
            <strong>{t(response.agrees ? (needs ? 'review.checkedOk' : 'review.agree') : needs ? 'review.checkedNotOk' : 'review.override')}</strong>
            {response.note && ` — ${response.note}`}
          </p>
        )
      )}
    </li>
  )
}
