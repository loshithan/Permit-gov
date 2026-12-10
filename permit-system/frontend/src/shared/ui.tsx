import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { enumLabel, errorMessage } from './format'

export function ErrorBanner({ error }: { error: unknown }) {
  const { t } = useTranslation()
  if (!error) return null
  return (
    <div role="alert" className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-800">
      {typeof error === 'string' ? error : errorMessage(t, error)}
    </div>
  )
}

export function InfoBanner({ children }: { children: ReactNode }) {
  return (
    <div role="status" className="rounded-md border border-green-300 bg-green-50 px-3 py-2 text-sm text-green-800">
      {children}
    </div>
  )
}

export function Loading() {
  const { t } = useTranslation()
  return <p className="text-sm text-slate-500">{t('common.loading')}</p>
}

const STATE_COLOURS: Record<string, string> = {
  APPROVED: 'bg-green-100 text-green-800',
  PERMIT_ISSUED: 'bg-green-100 text-green-800',
  COC_ISSUED: 'bg-green-100 text-green-800',
  REJECTED: 'bg-red-100 text-red-800',
  DEVIATIONS_FOUND: 'bg-red-100 text-red-800',
  INFO_REQUESTED: 'bg-amber-100 text-amber-800',
  DECISION_PENDING: 'bg-blue-100 text-blue-800',
}

export function StateBadge({ state }: { state: string }) {
  const { t } = useTranslation()
  return (
    <span className={`badge ${STATE_COLOURS[state] ?? 'bg-slate-100 text-slate-700'}`} data-testid="state-badge">
      {enumLabel(t, 'state', state)}
    </span>
  )
}

/**
 * Small data-loading hook: runs `fn` on mount and whenever `deps` change; `reload()` refetches.
 * Data from a previous `deps` value is never returned (avoids showing/acting on a different case).
 */
export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [tick, setTick] = useState(0)
  const depsKey = JSON.stringify(deps)
  const key = `${depsKey}#${tick}`
  const [res, setRes] = useState<{ key: string; depsKey: string; data: T | null; error: unknown }>({
    key: '',
    depsKey: '',
    data: null,
    error: null,
  })
  useEffect(() => {
    let cancelled = false
    fn()
      .then((data) => !cancelled && setRes({ key, depsKey, data, error: null }))
      .catch((error: unknown) => !cancelled && setRes((r) => ({ key, depsKey, data: r.depsKey === depsKey ? r.data : null, error })))
    return () => {
      cancelled = true
    }
    // `fn` is intentionally excluded: callers pass inline closures; `deps` drives refetching.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  const reload = useCallback(() => {
    setTick((n) => n + 1)
    return Promise.resolve()
  }, [])
  return {
    data: res.depsKey === depsKey ? res.data : null,
    error: res.key === key || res.depsKey === depsKey ? res.error : null,
    loading: res.key !== key,
    reload,
  }
}

export function Field({ label, children, htmlFor }: { label: string; children: ReactNode; htmlFor?: string }) {
  return (
    <div>
      <label className="label" htmlFor={htmlFor}>
        {label}
      </label>
      {children}
    </div>
  )
}
