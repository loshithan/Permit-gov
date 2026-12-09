import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { endpoints } from '../api/endpoints'
import type { Authority, RuleSetSyncResult } from '../api/types'
import { enumLabel, formatDateTime } from '../shared/format'
import { ErrorBanner, InfoBanner, Loading, useAsync } from '../shared/ui'

function authorityName(a: Authority, lang: string): string {
  const n = lang === 'si' ? a.name_si : lang === 'ta' ? a.name_ta : a.name_en
  return n || a.name_en || a.code
}

function show(v: unknown): string {
  if (typeof v === 'string') return v
  if (v && typeof v === 'object') {
    const o = v as Record<string, unknown>
    const msg = o.message ?? o.msg ?? o.error
    if (typeof msg === 'string') return o.field || o.path ? `${String(o.field ?? o.path)}: ${msg}` : msg
    return JSON.stringify(v)
  }
  return String(v)
}

/** LA RuleSet Admin: list versions, sync a draft from Google Sheets, review diff/validation, publish. */
export default function RuleSetConsole() {
  const { t, i18n } = useTranslation()
  const authorities = useAsync(() => endpoints.authorities(), [])
  const [authorityId, setAuthorityId] = useState('')
  const [sheetId, setSheetId] = useState('')
  const [sync, setSync] = useState<RuleSetSyncResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const defaultAuthority = (authorities.data ?? []).find((a) => /COUNCIL|SABHA/.test(a.institution_type)) ?? authorities.data?.[0]
  const selectedAuthorityId = authorityId || defaultAuthority?.id || ''

  const versions = useAsync(() => (selectedAuthorityId ? endpoints.rulesets(selectedAuthorityId) : Promise.resolve([])), [selectedAuthorityId])

  const runSync = async () => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      setSync(await endpoints.syncRuleset(selectedAuthorityId, sheetId.trim()))
      await versions.reload()
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  const publish = async (id: string) => {
    setBusy(true)
    setError(null)
    try {
      const v = await endpoints.publishRuleset(id)
      setNotice(t('admin.published', { version: v?.version ?? '' }))
      setSync(null)
      await versions.reload()
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  const diffEntries = sync ? (Array.isArray(sync.diff) ? sync.diff : sync.diff ? [sync.diff] : []) : []
  const hasErrors = !!sync && sync.validation_errors.length > 0
  const toConfirm = sync?.to_confirm ?? []

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">{t('admin.title')}</h1>
      <ErrorBanner error={error ?? authorities.error ?? versions.error} />
      {notice && <InfoBanner>{notice}</InfoBanner>}

      <section className="card space-y-3">
        <label className="label" htmlFor="authority">
          {t('admin.authority')}
        </label>
        <select id="authority" className="input max-w-md" value={selectedAuthorityId} onChange={(e) => { setAuthorityId(e.target.value); setSync(null) }}>
          {(authorities.data ?? []).map((a) => (
            <option key={a.id} value={a.id}>
              {a.code} — {authorityName(a, i18n.language)}
            </option>
          ))}
        </select>
      </section>

      <section className="card space-y-2">
        <h2 className="font-semibold">{t('admin.versions')}</h2>
        {versions.loading && <Loading />}
        {!versions.loading && (versions.data ?? []).length === 0 && <p className="text-sm text-slate-500">{t('admin.noVersions')}</p>}
        <table className="w-full text-left text-sm" data-testid="ruleset-versions">
          <tbody>
            {(versions.data ?? []).map((v) => (
              <tr key={v.id} className="border-b last:border-0">
                <td className="py-1 pr-3 font-mono">{v.version}</td>
                <td className="py-1 pr-3">
                  <span className="badge bg-slate-100 text-slate-700">{enumLabel(t, 'rulesetStatus', v.status)}</span>
                </td>
                <td className="py-1 pr-3">{formatDateTime(v.effective_from, i18n.language)}</td>
                <td className="py-1 pr-3 font-mono text-xs">{v.checksum_sha256?.slice(0, 12)}</td>
                <td className="py-1">
                  {v.status === 'DRAFT' && (
                    <button type="button" className="btn" disabled={busy} onClick={() => void publish(v.id)}>
                      {t('admin.publish')}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="card space-y-3">
        <h2 className="font-semibold">{t('admin.sync')}</h2>
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-64 flex-1">
            <label className="label" htmlFor="sheet-id">
              {t('admin.sheetId')}
            </label>
            <input id="sheet-id" className="input" value={sheetId} onChange={(e) => setSheetId(e.target.value)} />
          </div>
          <button type="button" className="btn btn-primary" disabled={busy || !sheetId.trim() || !selectedAuthorityId} onClick={() => void runSync()} data-testid="sync-button">
            {t('admin.syncButton')}
          </button>
        </div>
      </section>

      {sync && (
        <section className="card space-y-4" data-testid="sync-result">
          <h2 className="font-semibold">{t('admin.draftPreview')}</h2>

          <div>
            <h3 className="mb-1 text-sm font-semibold">{t('admin.diff')}</h3>
            {diffEntries.length === 0 ? (
              <p className="text-sm text-slate-500">{t('admin.noDiff')}</p>
            ) : (
              <ul className="space-y-1 font-mono text-xs">
                {diffEntries.map((d, i) => (
                  <li key={i} className="rounded bg-slate-50 px-2 py-1">
                    {show(d)}
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div>
            <h3 className="mb-1 text-sm font-semibold">{t('admin.validationErrors')}</h3>
            {hasErrors ? (
              <ul className="list-disc space-y-1 pl-5 text-sm text-red-700" data-testid="validation-errors">
                {sync.validation_errors.map((e, i) => (
                  <li key={i}>{show(e)}</li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-green-700">{t('admin.noValidationErrors')}</p>
            )}
          </div>

          <div>
            <h3 className="mb-1 flex items-center gap-2 text-sm font-semibold">
              {t('admin.toConfirm')}
              {toConfirm.length > 0 && (
                <span className="badge bg-amber-100 text-amber-800" data-testid="to-confirm-count">
                  {toConfirm.length}
                </span>
              )}
            </h3>
            {toConfirm.length === 0 ? (
              <p className="text-sm text-slate-500">{t('admin.noToConfirm')}</p>
            ) : (
              <>
                <p className="mb-1 text-xs text-amber-700">{t('admin.toConfirmHelp')}</p>
                <ul className="list-disc space-y-1 pl-5 text-sm" data-testid="to-confirm-list">
                  {toConfirm.map((c, i) => (
                    <li key={i}>{show(c)}</li>
                  ))}
                </ul>
              </>
            )}
          </div>

          <button type="button" className="btn btn-primary" disabled={busy || hasErrors} onClick={() => void publish(sync.draft_ruleset_id)} data-testid="publish-button">
            {t('admin.publish')}
          </button>
          {hasErrors && <p className="text-xs text-red-700">{t('admin.publishBlocked')}</p>}
        </section>
      )}
    </div>
  )
}
