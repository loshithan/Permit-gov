import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { endpoints } from '../api/endpoints'
import { enumLabel, formatDateTime } from '../shared/format'
import { ErrorBanner, Loading, StateBadge, useAsync } from '../shared/ui'
import CaseQueue from './CaseQueue'
import DocumentReviewCard, { toQuestionReviews, type ReviewDraft } from './DocumentReviewCard'
import HandoverCard from './HandoverCard'
import InspectionFindingsForm from './InspectionFindingsForm'

/** Site Inspection Workbench for the LA Technical Officer (records findings; decisions stay with the Authorised Officer). */
export default function LaTechnicalWorkbench() {
  const { t, i18n } = useTranslation()
  const [selected, setSelected] = useState<string | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)
  // The officer's confirm / override per review question for the selected case.
  const [reviewDraft, setReviewDraft] = useState<ReviewDraft>({})
  const selectCase = (id: string | null) => {
    setSelected(id)
    setReviewDraft({})
  }
  const detail = useAsync(() => (selected ? endpoints.caseDetail(selected) : Promise.resolve(null)), [selected, refreshKey])
  // The agent briefing is read-only here; the officer may not be entitled to it for every state.
  const handover = useAsync(() => (selected ? endpoints.handover(selected).catch(() => null) : Promise.resolve(null)), [selected, refreshKey])

  // Document & regulation review prepared with the inspection (absent until the case reaches inspection).
  const review = useAsync(() => (selected ? endpoints.documentReview(selected).catch(() => null) : Promise.resolve(null)), [selected, refreshKey])
  const officerReviews = toQuestionReviews(reviewDraft)

  const inspection = detail.data?.inspections?.find((i) => i.inspection_type === 'PRE_PERMIT_SITE' && i.outcome === 'SCHEDULED')

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">{t('tech.title')}</h1>
      <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
        <CaseQueue gateStates={['INSPECTION']} selectedId={selected} onSelect={selectCase} refreshKey={refreshKey} />
        <div className="space-y-4">
          {!selected && <p className="text-sm text-slate-500">{t('queue.selectPrompt')}</p>}
          {selected && detail.loading && <Loading />}
          <ErrorBanner error={detail.error} />
          {detail.data && (
            <>
              <div className="flex items-center gap-2 text-sm">
                <StateBadge state={detail.data.state} />
                {inspection?.scheduled_start && (
                  <span>
                    {t('inspection.slot')}: {formatDateTime(inspection.scheduled_start, i18n.language)}
                  </span>
                )}
              </div>

              <section className="card">
                <h3 className="mb-2 font-semibold">{t('tech.documents')}</h3>
                <ul className="grid gap-1 text-sm md:grid-cols-2">
                  {(detail.data.documents ?? []).map((d) => (
                    <li key={d.id}>
                      {enumLabel(t, 'docType', d.doc_type)} {d.filename && <span className="text-slate-500">({d.filename})</span>}
                    </li>
                  ))}
                </ul>
              </section>

              {handover.data && <HandoverCard pkg={handover.data} />}

              {review.data && (
                <DocumentReviewCard review={review.data} draft={inspection ? reviewDraft : undefined} onChange={inspection ? setReviewDraft : undefined} />
              )}

              {inspection ? (
                <InspectionFindingsForm
                  key={inspection.id}
                  caseId={detail.data.id}
                  inspection={inspection}
                  outcomes={['PASSED', 'ISSUES_FOUND']}
                  photoDocType="OTHER"
                  questionReviews={officerReviews.reviews}
                  questionReviewsValid={officerReviews.valid}
                  onDone={() => setRefreshKey((k) => k + 1)}
                />
              ) : (
                <p className="text-sm text-slate-500">{t('inspection.none')}</p>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  )
}
