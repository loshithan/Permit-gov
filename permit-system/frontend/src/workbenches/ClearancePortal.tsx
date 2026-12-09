import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { endpoints } from '../api/endpoints'
import { fileToBase64 } from '../api/client'
import { enumLabel } from '../shared/format'
import { ErrorBanner, Field, InfoBanner, Loading, useAsync } from '../shared/ui'
import FileInput from '../shared/FileInput'
import LanguageSwitcher from '../i18n/LanguageSwitcher'

/** External clearance-agency page. Authenticated only by the one-time token in the URL (no login). */
export default function ClearancePortal({ token }: { token: string }) {
  const { t } = useTranslation()
  const view = useAsync(() => endpoints.clearancePortalGet(token), [token])
  const [status, setStatus] = useState('APPROVED')
  const [conditions, setConditions] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [done, setDone] = useState(false)

  const submit = async () => {
    if (!file) return
    setBusy(true)
    setError(null)
    try {
      await endpoints.clearancePortalRespond(token, {
        status,
        conditions_text: conditions.trim(),
        response_filename: file.name,
        content_base64: await fileToBase64(file),
      })
      setDone(true)
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  const v = view.data
  return (
    <div className="mx-auto max-w-3xl space-y-4 p-4" data-testid="clearance-portal">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">{t('clearance.title')}</h1>
        <LanguageSwitcher />
      </div>
      <p className="text-sm text-slate-600">{t('clearance.intro')}</p>
      {view.loading && <Loading />}
      <ErrorBanner error={view.error} />
      {v && (
        <section className="card space-y-2">
          <h2 className="font-semibold">
            {t('clearance.caseExtract')} {v.case_ref ? `— ${v.case_ref}` : ''}
          </h2>
          {v.agency_code && (
            <p className="text-sm">
              {t('clearance.agency')}: <strong>{v.agency_code}</strong>
            </p>
          )}
          {v.summary && <p className="whitespace-pre-line text-sm">{v.summary}</p>}
          <ul className="list-disc pl-5 text-sm">
            {(v.documents ?? []).map((d, i) => (
              <li key={d.id ?? i}>
                {enumLabel(t, 'docType', d.doc_type)} {d.filename && <span className="text-slate-500">({d.filename})</span>}
              </li>
            ))}
          </ul>
        </section>
      )}

      {v && !done && (
        <section className="card space-y-3">
          <h2 className="font-semibold">{t('clearance.respond')}</h2>
          <Field label={t('clearance.status')} htmlFor="clearance-status">
            <select id="clearance-status" className="input max-w-xs" value={status} onChange={(e) => setStatus(e.target.value)}>
              {['APPROVED', 'CONDITIONAL', 'REJECTED'].map((s) => (
                <option key={s} value={s}>
                  {enumLabel(t, 'clearanceStatus', s)}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t('clearance.conditions')} htmlFor="clearance-conditions">
            <textarea id="clearance-conditions" className="input min-h-20" value={conditions} onChange={(e) => setConditions(e.target.value)} />
          </Field>
          <Field label={t('clearance.responseFile')}>
            <FileInput accept="application/pdf" onFile={setFile} testId="clearance-file" />
          </Field>
          <ErrorBanner error={error} />
          <button type="button" className="btn btn-primary" disabled={busy || !file || (status === 'CONDITIONAL' && !conditions.trim())} onClick={() => void submit()} data-testid="clearance-submit">
            {t('clearance.submit')}
          </button>
        </section>
      )}
      {done && <InfoBanner>{t('clearance.thanks')}</InfoBanner>}
    </div>
  )
}
