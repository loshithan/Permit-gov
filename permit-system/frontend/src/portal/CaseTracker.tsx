import { useTranslation } from 'react-i18next'
import { endpoints } from '../api/endpoints'
import type { TimelineEntry } from '../api/types'
import { daysUntil, enumLabel, formatDateTime } from '../shared/format'
import { ErrorBanner, Loading, StateBadge, useAsync } from '../shared/ui'
import LifecycleActions from './LifecycleActions'

interface Props {
  caseId: string
  onBack: () => void
  onResumeDraft: (caseId: string) => void
}

function entryTime(e: TimelineEntry): string {
  return e.at ?? e.created_at ?? ''
}

export default function CaseTracker({ caseId, onBack, onResumeDraft }: Props) {
  const { t, i18n } = useTranslation()
  const { data: c, error, loading, reload } = useAsync(() => endpoints.caseDetail(caseId), [caseId])

  if (loading && !c) return <Loading />
  if (!c) return <ErrorBanner error={error} />

  const timeline = [...(c.timeline ?? [])].sort((a, b) => entryTime(a).localeCompare(entryTime(b)))
  const remaining = daysUntil(c.permit?.valid_until)
  const fee = c.processing_fee_lkr ?? c.fee_amount

  return (
    <div className="space-y-4" data-testid="case-tracker">
      <div className="flex items-center justify-between">
        <button type="button" className="btn" onClick={onBack}>
          {t('common.back')}
        </button>
        <button type="button" className="btn" onClick={() => void reload()}>
          {t('common.refresh')}
        </button>
      </div>
      <ErrorBanner error={error} />

      <header className="card flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-semibold">{c.case_ref ?? t('tracker.draft')}</h1>
        <StateBadge state={c.state} />
        {c.ruleset_version && (
          <span className="text-xs text-slate-500">
            {t('common.ruleset')} {c.ruleset_version}
          </span>
        )}
        {c.state === 'DRAFT' && (
          <button type="button" className="btn btn-primary ml-auto" onClick={() => onResumeDraft(c.id)}>
            {t('tracker.continueDraft')}
          </button>
        )}
      </header>

      {c.state === 'INFO_REQUESTED' && (
        <div role="alert" className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900" data-testid="info-requested-banner">
          {t('tracker.infoRequested')}
          {c.info_request_message && <span className="block font-medium">{c.info_request_message}</span>}
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        {fee != null && (
          <section className="card">
            <h2 className="mb-1 font-semibold">{t('tracker.fee')}</h2>
            <p className="text-sm">
              {t('tracker.feeAmount', { amount: fee })} · {c.fee_paid ? t('tracker.paid') : t('tracker.unpaid')}
            </p>
          </section>
        )}
        {c.permit && (
          <section className="card" data-testid="permit-section">
            <h2 className="mb-1 font-semibold">{t('tracker.permit')}</h2>
            <p className="text-sm">
              {c.permit.permit_no} {c.permit.status && `· ${enumLabel(t, 'permitStatus', c.permit.status)}`}
            </p>
            {c.permit.valid_until && (
              <p className="text-sm">
                {t('tracker.validUntil')}: {formatDateTime(c.permit.valid_until, i18n.language)}
                {remaining !== null && (
                  <strong className={`ml-2 ${remaining < 0 ? 'text-red-700' : ''}`} data-testid="expiry-countdown">
                    {remaining >= 0 ? t('tracker.daysLeft', { days: remaining }) : t('tracker.expired')}
                  </strong>
                )}
              </p>
            )}
          </section>
        )}
        {c.certificate && (
          <section className="card">
            <h2 className="mb-1 font-semibold">{t('tracker.certificate')}</h2>
            <p className="text-sm">
              {c.certificate.coc_no} {c.certificate.status && `· ${enumLabel(t, 'certificateStatus', c.certificate.status)}`}
            </p>
            {(c.certificate.deviations ?? []).length > 0 && (
              <ul className="list-disc pl-5 text-sm">
                {c.certificate.deviations?.map((d, i) => (
                  <li key={i}>
                    {d.clause}: {d.expected} → {d.observed}
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
        {(c.clearances ?? []).length > 0 && (
          <section className="card">
            <h2 className="mb-1 font-semibold">{t('tracker.clearances')}</h2>
            <ul className="space-y-1 text-sm">
              {c.clearances?.map((cl) => (
                <li key={cl.id}>
                  {cl.agency_code} — {enumLabel(t, 'clearanceStatus', cl.status)}
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>

      <section className="card">
        <h2 className="mb-2 font-semibold">{t('tracker.timeline')}</h2>
        {timeline.length === 0 && <p className="text-sm text-slate-500">{t('tracker.noTimeline')}</p>}
        <ol className="space-y-3 border-l-2 border-slate-200 pl-4" data-testid="timeline">
          {timeline.map((e, i) => {
            const actor = e.officer_name ?? e.actor_name ?? e.agent_name ?? e.actor
            const what = e.decision ? enumLabel(t, 'decision', e.decision) : enumLabel(t, 'state', e.to_state ?? e.state)
            const kind = e.kind ?? e.type
            return (
              <li key={e.id ?? i} className="text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs text-slate-500">{formatDateTime(entryTime(e), i18n.language)}</span>
                  {kind && <span className="badge bg-slate-100 text-slate-700">{enumLabel(t, 'timelineKind', kind)}</span>}
                  {e.gate_name && <span className="text-xs text-slate-500">{enumLabel(t, 'gate', e.gate_name)}</span>}
                </div>
                <div>
                  {what && <strong>{what}</strong>} {actor && <span className="text-slate-600">— {actor}</span>}
                </div>
                {e.summary && <p className="text-slate-600">{e.summary}</p>}
                {e.rationale && (
                  <p className="text-slate-600">
                    {t('tracker.rationale')}: {e.rationale}
                  </p>
                )}
              </li>
            )
          })}
        </ol>
      </section>

      <LifecycleActions detail={c} onChanged={() => void reload()} />
    </div>
  )
}
