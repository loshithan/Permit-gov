import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { endpoints } from '../api/endpoints'
import { formatDateTime } from '../shared/format'
import { ErrorBanner, Loading, StateBadge, useAsync } from '../shared/ui'
import CaseTracker from './CaseTracker'
import IntakeWizard from './IntakeWizard'

type View = { kind: 'list' } | { kind: 'wizard'; caseId?: string } | { kind: 'tracker'; caseId: string }

/** Applicant landing page: own cases, start a new application, open the tracker. */
export default function PortalHome() {
  const { t, i18n } = useTranslation()
  const [view, setView] = useState<View>({ kind: 'list' })
  const { data, error, loading, reload } = useAsync(() => endpoints.cases(), [view.kind])

  if (view.kind === 'wizard') {
    return (
      <IntakeWizard
        caseId={view.caseId}
        onExit={() => setView({ kind: 'list' })}
        onSubmitted={(id) => setView({ kind: 'tracker', caseId: id })}
      />
    )
  }
  if (view.kind === 'tracker') {
    return (
      <CaseTracker
        caseId={view.caseId}
        onBack={() => setView({ kind: 'list' })}
        onResumeDraft={(id) => setView({ kind: 'wizard', caseId: id })}
      />
    )
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">{t('portal.title')}</h1>
        <div className="flex gap-2">
          <button type="button" className="btn" onClick={() => void reload()}>
            {t('common.refresh')}
          </button>
          <button type="button" className="btn btn-primary" onClick={() => setView({ kind: 'wizard' })} data-testid="new-application">
            {t('portal.newApplication')}
          </button>
        </div>
      </div>
      <ErrorBanner error={error} />
      {loading && <Loading />}
      {!loading && (data ?? []).length === 0 && <p className="text-sm text-slate-500">{t('portal.noCases')}</p>}
      <ul className="space-y-2">
        {(data ?? []).map((c) => (
          <li key={c.id}>
            <button
              type="button"
              className="card flex w-full items-center justify-between text-left hover:bg-slate-50"
              onClick={() => setView({ kind: 'tracker', caseId: c.id })}
              data-testid="case-row"
            >
              <span className="font-medium">{c.case_ref ?? t('tracker.draft')}</span>
              <span className="flex items-center gap-3 text-xs text-slate-500">
                {c.updated_at && formatDateTime(c.updated_at, i18n.language)}
                <StateBadge state={c.state} />
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
