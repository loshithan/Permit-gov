import { useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { endpoints } from '../api/endpoints'
import { newIdempotencyKey } from '../api/client'
import type { CaseDetail } from '../api/types'
import { ErrorBanner, Field, InfoBanner } from '../shared/ui'
import FileInput from '../shared/FileInput'

const APPEALABLE = ['REJECTED', 'DEVIATIONS_FOUND']
const RENEWABLE = ['PERMIT_ISSUED', 'CONSTRUCTION', 'PERMIT_EXPIRED']

interface Props {
  detail: CaseDetail
  onChanged: () => void
}

/** Applicant-side lifecycle actions: info-response, start construction, CoC request, renewal, appeal. */
export default function LifecycleActions({ detail, onChanged }: Props) {
  const { t } = useTranslation()
  const s = detail.state
  const panels: ReactNode[] = []
  if (s === 'INFO_REQUESTED') panels.push(<InfoResponse key="info" detail={detail} onChanged={onChanged} />)
  if (s === 'PERMIT_ISSUED') panels.push(<StartConstruction key="start" detail={detail} onChanged={onChanged} />)
  if (s === 'CONSTRUCTION') panels.push(<CocRequest key="coc" detail={detail} onChanged={onChanged} />)
  if (RENEWABLE.includes(s)) panels.push(<Renewal key="renewal" detail={detail} onChanged={onChanged} />)
  if (APPEALABLE.includes(s)) panels.push(<Appeal key="appeal" detail={detail} onChanged={onChanged} />)
  if (panels.length === 0) return null
  return (
    <section className="space-y-4" aria-label={t('lifecycle.title')} data-testid="lifecycle-actions">
      <h2 className="font-semibold">{t('lifecycle.title')}</h2>
      {panels}
    </section>
  )
}

/** Shared submit helper: one idempotency key per attempt-set, regenerated after success. */
function useAction(onChanged: () => void) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [done, setDone] = useState(false)
  const keyRef = useRef(newIdempotencyKey())
  const run = async (fn: (key: string) => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await fn(keyRef.current)
      keyRef.current = newIdempotencyKey()
      setDone(true)
      onChanged()
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, done, run }
}

async function uploadAll(caseId: string, docType: string, files: File[]): Promise<string[]> {
  const ids: string[] = []
  for (const f of files) ids.push((await endpoints.uploadDocument(caseId, docType, f)).id)
  return ids
}

function FileList({ files, onAdd, label }: { files: File[]; onAdd: (f: File) => void; label: string }) {
  return (
    <div>
      <span className="label">{label}</span>
      <FileInput onFile={(f) => f && onAdd(f)} />
      <ul className="mt-1 text-xs text-slate-600">
        {files.map((f, i) => (
          <li key={i}>{f.name}</li>
        ))}
      </ul>
    </div>
  )
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="card space-y-3">
      <h3 className="font-medium">{title}</h3>
      {children}
    </div>
  )
}

function InfoResponse({ detail, onChanged }: Props) {
  const { t } = useTranslation()
  const [message, setMessage] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const { busy, error, done, run } = useAction(onChanged)
  return (
    <Panel title={t('lifecycle.infoResponse')}>
      {detail.info_request_message && (
        <p className="rounded bg-amber-50 px-3 py-2 text-sm" data-testid="info-request-message">
          {detail.info_request_message}
        </p>
      )}
      <Field label={t('lifecycle.message')} htmlFor="info-message">
        <textarea id="info-message" className="input min-h-24" value={message} onChange={(e) => setMessage(e.target.value)} />
      </Field>
      <FileList files={files} onAdd={(f) => setFiles([...files, f])} label={t('lifecycle.attachDocs')} />
      <ErrorBanner error={error} />
      {done && <InfoBanner>{t('lifecycle.sent')}</InfoBanner>}
      <button
        type="button"
        className="btn btn-primary"
        disabled={busy || !message.trim()}
        data-testid="send-info-response"
        onClick={() =>
          void run(async (key) => {
            const ids = await uploadAll(detail.id, 'OTHER', files)
            await endpoints.infoResponse(detail.id, { message: message.trim(), document_ids: ids, idempotency_key: key })
          })
        }
      >
        {t('lifecycle.sendResponse')}
      </button>
    </Panel>
  )
}

function StartConstruction({ detail, onChanged }: Props) {
  const { t } = useTranslation()
  const { busy, error, done, run } = useAction(onChanged)
  return (
    <Panel title={t('lifecycle.startConstruction')}>
      <p className="text-sm text-slate-600">{t('lifecycle.startConstructionHelp')}</p>
      <ErrorBanner error={error} />
      {done && <InfoBanner>{t('lifecycle.sent')}</InfoBanner>}
      <button type="button" className="btn" disabled={busy} onClick={() => void run((key) => endpoints.startConstruction(detail.id, key).then(() => undefined))}>
        {t('lifecycle.startConstructionButton')}
      </button>
    </Panel>
  )
}

function CocRequest({ detail, onChanged }: Props) {
  const { t } = useTranslation()
  const [files, setFiles] = useState<File[]>([])
  const [signed, setSigned] = useState(false)
  const { busy, error, done, run } = useAction(onChanged)
  return (
    <Panel title={t('lifecycle.cocRequest')}>
      <FileList files={files} onAdd={(f) => setFiles([...files, f])} label={t('lifecycle.asBuiltDocs')} />
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={signed} onChange={(e) => setSigned(e.target.checked)} />
        {t('lifecycle.declaration')}
      </label>
      <ErrorBanner error={error} />
      {done && <InfoBanner>{t('lifecycle.sent')}</InfoBanner>}
      <button
        type="button"
        className="btn btn-primary"
        disabled={busy || !signed || files.length === 0}
        onClick={() =>
          void run(async (key) => {
            const ids = await uploadAll(detail.id, 'AS_BUILT_PHOTO', files)
            await endpoints.cocRequest(detail.id, { as_built_document_ids: ids, declaration_signed: true, idempotency_key: key })
          })
        }
      >
        {t('lifecycle.requestCoc')}
      </button>
    </Panel>
  )
}

function Renewal({ detail, onChanged }: Props) {
  const { t } = useTranslation()
  const [months, setMonths] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const { busy, error, done, run } = useAction(onChanged)
  const m = Number.parseInt(months, 10)
  return (
    <Panel title={t('lifecycle.renewal')}>
      <p className="text-sm text-slate-600">{t('lifecycle.renewalHelp')}</p>
      <Field label={t('lifecycle.extensionMonths')} htmlFor="renewal-months">
        <input id="renewal-months" type="number" min="1" className="input max-w-32" value={months} onChange={(e) => setMonths(e.target.value)} />
      </Field>
      <FileList files={files} onAdd={(f) => setFiles([...files, f])} label={t('lifecycle.workStartedEvidence')} />
      <ErrorBanner error={error} />
      {done && <InfoBanner>{t('lifecycle.sent')}</InfoBanner>}
      <button
        type="button"
        className="btn btn-primary"
        disabled={busy || !(m >= 1) || files.length === 0}
        onClick={() =>
          void run(async (key) => {
            const ids = await uploadAll(detail.id, 'OTHER', files)
            await endpoints.renewalRequest(detail.id, { requested_extension_months: m, work_started_evidence_doc_ids: ids, idempotency_key: key })
          })
        }
      >
        {t('lifecycle.requestRenewal')}
      </button>
    </Panel>
  )
}

function Appeal({ detail, onChanged }: Props) {
  const { t } = useTranslation()
  const [grounds, setGrounds] = useState('')
  const { busy, error, done, run } = useAction(onChanged)
  return (
    <Panel title={t('lifecycle.appeal')}>
      <Field label={t('lifecycle.grounds')} htmlFor="appeal-grounds">
        <textarea id="appeal-grounds" className="input min-h-24" value={grounds} onChange={(e) => setGrounds(e.target.value)} />
      </Field>
      <ErrorBanner error={error} />
      {done && <InfoBanner>{t('lifecycle.sent')}</InfoBanner>}
      <button
        type="button"
        className="btn btn-primary"
        disabled={busy || !grounds.trim()}
        onClick={() => void run((key) => endpoints.appeal(detail.id, { grounds: grounds.trim(), idempotency_key: key }).then(() => undefined))}
      >
        {t('lifecycle.fileAppeal')}
      </button>
    </Panel>
  )
}
