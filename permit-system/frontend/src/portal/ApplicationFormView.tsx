import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { enumLabel } from '../shared/format'
import type { OcrFlag, OcrStatus } from './ocr'
import {
  LAND_TYPES,
  SECTIONS,
  feeFor,
  isRequired,
  isVisible,
  type Field,
  type FieldError,
  type Files,
  type Values,
} from './applicationForm'

export interface AuthorityOption {
  id: string
  name: string
}

const money = (n: number) => `LKR ${n.toLocaleString('en-LK', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`

interface EditorProps {
  values: Values
  files: Files
  errors: Record<string, FieldError>
  laOptions: AuthorityOption[]
  dsOptions: AuthorityOption[]
  /** OCR hints per form field (auto-filled / manual entry needed / conflict). */
  ocr: Record<string, OcrFlag>
  /** OCR progress per upload field. */
  ocrState: Record<string, OcrStatus>
  onValue: (id: string, value: string) => void
  onFiles: (id: string, files: File[]) => void
}

function OcrNote({ id, flag, onUse }: { id: string; flag: OcrFlag; onUse: () => void }) {
  const { t } = useTranslation()
  const source = t(`intake.form.ocr.source.${flag.docType}`)
  if (flag.status === 'auto') {
    return (
      <p data-testid={`ocr-auto-${id}`} className="mt-1 text-xs text-green-800">
        ✓ {t('intake.form.ocr.auto', { source })}
      </p>
    )
  }
  const manual = flag.status === 'manual'
  return (
    <div data-testid={`ocr-${flag.status}-${id}`} role="status" className="mt-1 rounded border border-amber-300 bg-amber-50 px-2 py-1 text-xs text-amber-900">
      ⚠ {manual ? t('intake.form.ocr.manual', { source }) : t('intake.form.ocr.conflict', { source, value: flag.value })}
      {manual && flag.value && <> · {t('intake.form.ocr.guess', { value: flag.value })}</>}
      {flag.value && (
        <>
          {' '}
          <button type="button" className="font-semibold underline" onClick={onUse}>
            {t('intake.form.ocr.useGuess')}
          </button>
        </>
      )}
    </div>
  )
}

function OcrProgress({ id, status }: { id: string; status: OcrStatus }) {
  const { t } = useTranslation()
  const text =
    status.phase === 'reading'
      ? t('intake.form.ocr.reading')
      : status.phase === 'failed'
        ? t('intake.form.ocr.failed')
        : status.phase === 'unsupported'
          ? t('intake.form.ocr.unsupported')
          : status.filled
            ? t('intake.form.ocr.filled', { count: status.filled })
            : t('intake.form.ocr.none')
  const warn = status.phase === 'failed' || status.phase === 'unsupported' || (status.phase === 'done' && !status.filled)
  return (
    <p data-testid={`ocr-status-${id}`} role="status" className={`mt-1 text-xs ${warn ? 'font-semibold text-amber-800' : 'text-slate-600'}`}>
      {text}
    </p>
  )
}

function ErrorText({ id, error }: { id: string; error?: FieldError }) {
  const { t } = useTranslation()
  if (!error) return null
  return (
    <p id={`e-${id}`} role="alert" className="mt-1 text-xs font-semibold text-red-700">
      {t(`intake.form.err.${error.code}`, { max: error.max })}
    </p>
  )
}

function Label({ f, values, htmlFor, as: As = 'label' }: { f: Field; values: Values; htmlFor?: string; as?: 'label' | 'span' }) {
  return (
    <As className="label" {...(As === 'label' ? { htmlFor } : { id: `l-${f.id}` })}>
      {f.label}
      {isRequired(f, values) && (
        <span className="ml-0.5 text-red-600" aria-hidden="true">
          *
        </span>
      )}
      {f.si && (
        <span className="block text-xs font-normal text-slate-500" lang="si">
          {f.si}
        </span>
      )}
    </As>
  )
}

function FieldView({ f, p }: { f: Field; p: EditorProps }) {
  const { t } = useTranslation()
  const { values, files, errors, onValue, onFiles } = p
  const error = errors[f.id]
  const id = `f-${f.id}`
  const value = values[f.id] ?? ''
  const invalid = error ? { 'aria-invalid': true, 'aria-describedby': `e-${f.id}` } : {}
  const flag = p.ocr[f.id]
  const flagCls = flag?.status === 'auto' ? '!border-green-600' : flag ? '!border-amber-500 bg-amber-50' : ''
  const inputCls = `input ${error ? '!border-red-600 bg-red-50' : flagCls}`
  const wide = f.type === 'textarea' || f.type === 'fee' || f.type === 'checkbox' || (f.type === 'radio' && (f.options?.length ?? 0) > 3)
  const hint = f.hint ? <p className="mt-1 text-xs text-slate-500">{f.hint}</p> : null
  let control: ReactNode

  switch (f.type) {
    case 'radio':
      control = (
        <>
          <Label f={f} values={values} as="span" />
          <div role="radiogroup" aria-labelledby={`l-${f.id}`} className="flex flex-wrap gap-2" {...invalid}>
            {(f.options ?? []).map((o) => (
              <label key={o} className="cursor-pointer">
                <input type="radio" className="peer sr-only" name={f.id} value={o} checked={value === o} onChange={() => onValue(f.id, o)} />
                <span className="inline-block rounded-full border border-slate-300 bg-white px-3 py-1 text-sm peer-checked:border-blue-700 peer-checked:bg-blue-700 peer-checked:font-semibold peer-checked:text-white peer-focus-visible:ring-2 peer-focus-visible:ring-blue-600">
                  {o}
                </span>
              </label>
            ))}
          </div>
        </>
      )
      break
    case 'checkbox':
      control = (
        <label className={`flex cursor-pointer items-start gap-2 text-sm font-semibold ${error ? 'text-red-700' : ''}`}>
          <input id={id} type="checkbox" className="mt-1" checked={value === 'true'} onChange={(e) => onValue(f.id, e.target.checked ? 'true' : '')} {...invalid} />
          <span>
            {f.label}
            {isRequired(f, values) && <span className="ml-0.5 text-red-600">*</span>}
          </span>
        </label>
      )
      break
    case 'textarea':
      control = (
        <>
          <Label f={f} values={values} htmlFor={id} />
          <textarea id={id} rows={3} className={inputCls} value={value} onChange={(e) => onValue(f.id, e.target.value)} {...invalid} />
        </>
      )
      break
    case 'select':
      control = (
        <>
          <Label f={f} values={values} htmlFor={id} />
          <select id={id} className={inputCls} value={value} onChange={(e) => onValue(f.id, e.target.value)} {...invalid}>
            <option value="">{t('common.select')}</option>
            {(f.options ?? []).map((o) => (
              <option key={o}>{o}</option>
            ))}
          </select>
        </>
      )
      break
    case 'authority':
    case 'dsAuthority': {
      const opts = f.type === 'authority' ? p.laOptions : p.dsOptions
      control = (
        <>
          <Label f={f} values={values} htmlFor={f.type === 'authority' ? 'authority' : 'ds-authority'} />
          <select id={f.type === 'authority' ? 'authority' : 'ds-authority'} className={inputCls} value={value} onChange={(e) => onValue(f.id, e.target.value)} {...invalid}>
            <option value="">{t('common.select')}</option>
            {opts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
        </>
      )
      break
    }
    case 'landType':
      control = (
        <>
          <Label f={f} values={values} htmlFor={id} />
          <select id={id} className={inputCls} value={value} onChange={(e) => onValue(f.id, e.target.value)} {...invalid}>
            {LAND_TYPES.map((lt) => (
              <option key={lt} value={lt}>
                {enumLabel(t, 'landType', lt)}
              </option>
            ))}
          </select>
        </>
      )
      break
    case 'file': {
      const chosen = files[f.id] ?? []
      control = (
        <>
          <Label f={f} values={values} htmlFor={id} />
          <input
            id={id}
            type="file"
            multiple={f.multiple}
            data-testid={`file-${f.id}`}
            accept=".pdf,.jpg,.jpeg,.png,.dwg,.doc,.docx"
            aria-label={`${f.label} – ${t('common.chooseFile')}`}
            className="block w-full text-sm text-slate-700 file:mr-3 file:rounded-md file:border file:border-slate-300 file:bg-white file:px-3 file:py-1.5 file:text-sm"
            onChange={(e) => onFiles(f.id, Array.from(e.target.files ?? []))}
            {...invalid}
          />
          {chosen.length > 0 && <p className="mt-1 text-xs text-slate-600">{chosen.map((c) => c.name).join(', ')}</p>}
          {p.ocrState[f.id] && <OcrProgress id={f.id} status={p.ocrState[f.id]} />}
        </>
      )
      break
    }
    case 'fee': {
      const fee = feeFor(values)
      const rows: [string, number, boolean][] = [
        [t('intake.form.feeProcessing'), fee.processing, false],
        [t('intake.form.feeSscl'), fee.sscl, false],
        [t('intake.form.feeVat'), fee.vat, false],
        [t('intake.form.feeTransport'), fee.transport, false],
        [t('intake.form.feeTotal'), fee.total, true],
      ]
      control = (
        <>
          <span className="label">{f.label}</span>
          <table className="w-full overflow-hidden rounded-md border border-slate-200 text-sm" data-testid="fee-table">
            <tbody>
              {rows.map(([label, amount, total]) => (
                <tr key={label} className={total ? 'bg-blue-50 font-bold' : 'border-b border-slate-200'}>
                  <td className="px-3 py-2">{label}</td>
                  <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">{money(amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-1 text-xs text-slate-500">{t('intake.form.feeEstimateNote')}</p>
        </>
      )
      break
    }
    default: {
      const readOnly = f.readOnly
      control = (
        <>
          <Label f={f} values={values} htmlFor={id} />
          <input
            id={id}
            type={f.type}
            className={`${inputCls} ${readOnly ? 'bg-slate-100' : ''}`}
            value={readOnly ? values.floorArea ?? '' : value}
            readOnly={readOnly}
            tabIndex={readOnly ? -1 : undefined}
            min={f.type === 'number' ? 0 : undefined}
            max={f.max}
            step={f.type === 'number' ? (f.step ?? 'any') : undefined}
            inputMode={f.type === 'number' ? 'decimal' : undefined}
            autoComplete={f.type === 'email' ? 'email' : undefined}
            onChange={(e) => onValue(f.id, e.target.value)}
            {...invalid}
          />
        </>
      )
    }
  }

  return (
    <div data-field={f.id} className={wide ? 'md:col-span-2' : undefined}>
      {control}
      {f.type !== 'fee' && hint}
      {flag && <OcrNote id={f.id} flag={flag} onUse={() => flag.value && onValue(f.id, flag.value)} />}
      <ErrorText id={f.id} error={error} />
    </div>
  )
}

export function ApplicationForm(p: EditorProps) {
  const { t } = useTranslation()
  const jump = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  return (
    <div data-testid="application-form" className="space-y-4">
      <nav aria-label={t('intake.form.jump')} className="sticky top-0 z-10 -mx-1 overflow-x-auto bg-slate-50/95 px-1 py-2">
        <ul className="flex gap-2">
          {SECTIONS.map((s) => (
            <li key={s.id}>
              <button type="button" className="whitespace-nowrap rounded-full border border-slate-300 bg-white px-3 py-1 text-xs hover:border-blue-600" onClick={() => jump(s.id)}>
                {s.n} · {s.title.split(' and ')[0]}
              </button>
            </li>
          ))}
        </ul>
      </nav>
      <p className="text-sm text-slate-600">{t('intake.form.requiredNote')}</p>
      {SECTIONS.map((s) => (
        <fieldset key={s.id} id={s.id} className="card min-w-0 scroll-mt-14">
          <legend className="px-2 text-base font-semibold">
            <span className="mr-2 inline-grid min-w-7 place-items-center rounded-full bg-blue-700 px-2 text-sm text-white">{s.n}</span>
            {s.title}
            <span className="ml-2 text-xs font-normal text-slate-500" lang="si">
              {s.si}
            </span>
          </legend>
          <div className="grid gap-x-6 gap-y-4 md:grid-cols-2">
            {s.fields.filter((f) => isVisible(f, p.values)).map((f) => (
              <FieldView key={f.id} f={f} p={p} />
            ))}
          </div>
        </fieldset>
      ))}
    </div>
  )
}

export function ApplicationSummary({ values, files, laOptions, dsOptions }: Pick<EditorProps, 'values' | 'files' | 'laOptions' | 'dsOptions'>) {
  const { t } = useTranslation()
  const fee = feeFor(values)
  const display = (f: Field): string => {
    const v = values[f.id] ?? ''
    if (f.type === 'file') return (files[f.id] ?? []).map((x) => x.name).join(', ')
    if (f.type === 'checkbox') return v === 'true' ? '✓' : ''
    if (f.type === 'authority') return laOptions.find((a) => a.id === v)?.name ?? ''
    if (f.type === 'dsAuthority') return dsOptions.find((a) => a.id === v)?.name ?? ''
    if (f.type === 'landType') return enumLabel(t, 'landType', v)
    if (f.readOnly) return values.floorArea ?? ''
    return v
  }
  return (
    <div id="print-area" data-testid="application-summary" className="space-y-3">
      {SECTIONS.map((s) => (
        <section key={s.id} className="card break-inside-avoid">
          <h3 className="mb-2 font-semibold">
            {s.n}. {s.title}
          </h3>
          <dl className="grid gap-x-4 gap-y-1 text-sm md:grid-cols-[minmax(160px,35%)_1fr]">
            {s.fields
              .filter((f) => isVisible(f, values))
              .map((f) =>
                f.type === 'fee' ? (
                  <FeeRows key={f.id} fee={fee} />
                ) : (
                  <Row key={f.id} label={f.label} value={display(f)} />
                ),
              )}
          </dl>
        </section>
      ))}
    </div>
  )
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <>
      <dt className="text-slate-500">{label}</dt>
      <dd className="whitespace-pre-wrap break-words">{value || <span className="text-slate-400">—</span>}</dd>
    </>
  )
}

function FeeRows({ fee }: { fee: ReturnType<typeof feeFor> }) {
  const { t } = useTranslation()
  return (
    <>
      <Row label={t('intake.form.feeProcessing')} value={money(fee.processing)} />
      <Row label={t('intake.form.feeSscl')} value={money(fee.sscl)} />
      <Row label={t('intake.form.feeVat')} value={money(fee.vat)} />
      <Row label={t('intake.form.feeTransport')} value={money(fee.transport)} />
      <Row label={t('intake.form.feeTotal')} value={money(fee.total)} />
    </>
  )
}
