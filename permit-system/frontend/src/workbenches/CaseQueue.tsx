import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { endpoints } from '../api/endpoints'
import { ErrorBanner, Loading, StateBadge, useAsync } from '../shared/ui'

interface Props {
  /** States in which this role has a gate to act on. */
  gateStates: string[]
  selectedId: string | null
  onSelect: (id: string) => void
  /** Change to force a reload (e.g. after a decision). */
  refreshKey?: number
}

export default function CaseQueue({ gateStates, selectedId, onSelect, refreshKey = 0 }: Props) {
  const { t } = useTranslation()
  const [showAll, setShowAll] = useState(false)
  const { data, error, loading, reload } = useAsync(() => endpoints.cases(), [refreshKey])
  const cases = (data ?? []).filter((c) => showAll || gateStates.includes(c.state))
  return (
    <aside className="card space-y-3" data-testid="case-queue">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">{t('queue.title')}</h2>
        <button type="button" className="btn" onClick={() => void reload()}>
          {t('common.refresh')}
        </button>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />
        {t('queue.showAll')}
      </label>
      <ErrorBanner error={error} />
      {loading && <Loading />}
      {!loading && cases.length === 0 && <p className="text-sm text-slate-500">{t('queue.empty')}</p>}
      <ul className="space-y-2">
        {cases.map((c) => (
          <li key={c.id}>
            <button
              type="button"
              onClick={() => onSelect(c.id)}
              data-testid="queue-item"
              className={`w-full rounded-md border px-3 py-2 text-left text-sm ${selectedId === c.id ? 'border-blue-600 bg-blue-50' : 'border-slate-200 hover:bg-slate-50'}`}
            >
              <div className="font-medium">{c.case_ref ?? c.id.slice(0, 8)}</div>
              <StateBadge state={c.state} />
            </button>
          </li>
        ))}
      </ul>
    </aside>
  )
}
