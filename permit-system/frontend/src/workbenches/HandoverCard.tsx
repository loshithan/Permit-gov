import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Deviation, HandoverPackage, RecordHumanDecisionRequest } from '../api/types'
import { newIdempotencyKey } from '../api/client'
import { enumLabel, formatPercent } from '../shared/format'
import { ErrorBanner } from '../shared/ui'
import { DepartureRationale, MIN_RATIONALE_LENGTH, rationaleGateSatisfied } from './DepartureRationale'

const RULE_COLOURS: Record<string, string> = {
  PASS: 'bg-green-100 text-green-800',
  FAIL: 'bg-red-100 text-red-800',
  CONFLICT: 'bg-amber-100 text-amber-800',
  MISSING: 'bg-amber-100 text-amber-800',
  INFO: 'bg-slate-100 text-slate-700',
}

export function ConfidenceBadge({ score }: { score: number }) {
  const { t } = useTranslation()
  return (
    <span className="badge bg-indigo-100 text-indigo-800" data-testid="confidence-badge">
      {t('handover.confidence')}: {formatPercent(score)}
    </span>
  )
}

export type ExtraMode = 'none' | 'conditions' | 'deviations'

export interface DecisionExtras {
  deviations: Deviation[]
}

interface Props {
  pkg: HandoverPackage
  /** Current Case.state_version (optimistic lock). Required to submit a decision. */
  stateVersion?: number
  /** Restrict the decision options to those that this workbench handles. */
  allowedDecisions?: string[]
  /** Extra entry list: UDA conditions or CoC deviations. */
  extra?: ExtraMode
  /** When omitted the card is read-only. */
  onDecide?: (req: RecordHumanDecisionRequest, extras: DecisionExtras) => Promise<void> | void
}

function SectionTitle({ children }: { children: string }) {
  return <h3 className="mb-1 text-sm font-semibold uppercase tracking-wide text-slate-500">{children}</h3>
}

export function HandoverCard({ pkg, stateVersion, allowedDecisions, extra = 'none', onDecide }: Props) {
  const { t } = useTranslation()
  const [decision, setDecision] = useState('')
  const [rationale, setRationale] = useState('')
  const [conditions, setConditions] = useState<string[]>([])
  const [conditionDraft, setConditionDraft] = useState('')
  const [deviations, setDeviations] = useState<Deviation[]>([])
  const [devDraft, setDevDraft] = useState<Deviation>({ clause: '', expected: '', observed: '', severity: 'MINOR' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const keyRef = useRef(newIdempotencyKey())

  const options = allowedDecisions
    ? pkg.available_options.filter((o) => allowedDecisions.includes(o))
    : pkg.available_options

  const gateOk = rationaleGateSatisfied(decision, pkg.agent_recommendation, rationale)
  const deviationOk = !(extra === 'deviations' && decision === 'REFUSE_COC') || deviations.length > 0
  const canSubmit = !!onDecide && !busy && stateVersion !== undefined && !!decision && gateOk && deviationOk

  const addCondition = () => {
    const c = conditionDraft.trim()
    if (!c) return
    setConditions([...conditions, c])
    setConditionDraft('')
  }
  const addDeviation = () => {
    if (!devDraft.clause.trim() || !devDraft.observed.trim()) return
    setDeviations([...deviations, devDraft])
    setDevDraft({ clause: '', expected: '', observed: '', severity: 'MINOR' })
  }

  const submit = async () => {
    if (!canSubmit || !onDecide || stateVersion === undefined) return
    setBusy(true)
    setError(null)
    const conditionLines =
      extra === 'deviations'
        ? deviations.map((d) => `${d.clause}: ${d.expected} -> ${d.observed} (${d.severity})`)
        : conditions
    const req: RecordHumanDecisionRequest = {
      gate_name: pkg.gate_name,
      decision,
      rationale: rationale.trim() || undefined,
      cited_rules: pkg.cited_rules.map((r) => r.rule_id),
      conditions: conditionLines.length ? conditionLines : undefined,
      expected_state_version: stateVersion,
      idempotency_key: keyRef.current,
    }
    try {
      await onDecide(req, { deviations })
      keyRef.current = newIdempotencyKey()
      setDecision('')
      setRationale('')
      setConditions([])
      setDeviations([])
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <article className="card space-y-5" data-testid="handover-card" aria-label={t('handover.title')}>
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold">{t('handover.title')}</h2>
          <p className="text-sm text-slate-600">
            {pkg.case_ref ?? pkg.case_id} · {enumLabel(t, 'gate', pkg.gate_name)} · {enumLabel(t, 'state', pkg.state)}
            {pkg.ruleset_version && ` · ${t('common.ruleset')} ${pkg.ruleset_version}`}
          </p>
        </div>
      </header>

      {pkg.handover_reasons.length > 0 && (
        <section>
          <SectionTitle>{t('handover.reasons')}</SectionTitle>
          <ul className="flex flex-wrap gap-2">
            {pkg.handover_reasons.map((r) => (
              <li key={r} className="badge bg-amber-100 text-amber-800">
                {enumLabel(t, 'handoverReason', r)}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <SectionTitle>{t('handover.summary')}</SectionTitle>
        <p className="whitespace-pre-line text-sm" data-testid="handover-summary">
          {pkg.summary}
        </p>
      </section>

      <section>
        <SectionTitle>{t('handover.evidence')}</SectionTitle>
        {pkg.evidence.length === 0 ? (
          <p className="text-sm text-slate-500">{t('handover.noEvidence')}</p>
        ) : (
          <ul className="space-y-1 text-sm">
            {pkg.evidence.map((e, i) => (
              <li key={e.document_id ?? i} className="rounded border border-slate-200 px-2 py-1">
                <span className="font-medium">{enumLabel(t, 'docType', e.doc_type)}</span>
                {e.excerpt_or_finding && <span className="text-slate-600"> — {e.excerpt_or_finding}</span>}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section>
        <SectionTitle>{t('handover.citedRules')}</SectionTitle>
        {pkg.cited_rules.length === 0 ? (
          <p className="text-sm text-slate-500">{t('handover.noRules')}</p>
        ) : (
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b text-xs text-slate-500">
                <th className="py-1 pr-2">{t('handover.ruleId')}</th>
                <th className="py-1 pr-2">{t('handover.clause')}</th>
                <th className="py-1">{t('handover.ruleStatus')}</th>
              </tr>
            </thead>
            <tbody>
              {pkg.cited_rules.map((r) => (
                <tr key={r.rule_id} className="border-b last:border-0">
                  <td className="py-1 pr-2 font-mono text-xs">{r.rule_id}</td>
                  <td className="py-1 pr-2">{r.clause}</td>
                  <td className="py-1">
                    {r.status && (
                      <span className={`badge ${RULE_COLOURS[r.status] ?? 'bg-slate-100'}`}>{enumLabel(t, 'ruleStatus', r.status)}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section>
        <SectionTitle>{t('handover.recommendation')}</SectionTitle>
        <p className="flex flex-wrap items-center gap-2 text-sm">
          <strong data-testid="agent-recommendation">{enumLabel(t, 'decision', pkg.agent_recommendation)}</strong>
          <ConfidenceBadge score={pkg.confidence_score} />
        </p>
        <p className="mt-1 text-xs text-slate-500">{t('handover.agentsAdvise')}</p>
      </section>

      <section>
        <SectionTitle>{t('handover.options')}</SectionTitle>
        {options.length === 0 && <p className="text-sm text-slate-500">{t('handover.noOptions')}</p>}
        <div role="radiogroup" aria-label={t('handover.options')} className="flex flex-wrap gap-3">
          {options.map((o) => (
            <label
              key={o}
              className={`flex cursor-pointer items-center gap-2 rounded-md border px-3 py-1.5 text-sm ${decision === o ? 'border-blue-600 bg-blue-50' : 'border-slate-300'}`}
            >
              <input
                type="radio"
                name="decision"
                value={o}
                checked={decision === o}
                disabled={!onDecide}
                onChange={() => setDecision(o)}
              />
              {enumLabel(t, 'decision', o)}
              {o === pkg.agent_recommendation && <span className="text-xs text-slate-500">({t('handover.recommended')})</span>}
            </label>
          ))}
        </div>
      </section>

      {onDecide && (
        <section className="space-y-3 border-t pt-4">
          {decision && (
            <DepartureRationale
              decision={decision}
              recommendation={pkg.agent_recommendation}
              value={rationale}
              onChange={setRationale}
            />
          )}

          {extra === 'conditions' && (
            <div>
              <label className="label" htmlFor="condition-draft">
                {t('decision.conditions')}
              </label>
              <ul className="mb-2 list-disc pl-5 text-sm" data-testid="conditions-list">
                {conditions.map((c, i) => (
                  <li key={`${c}-${i}`}>
                    {c}{' '}
                    <button type="button" className="text-xs text-red-700 underline" onClick={() => setConditions(conditions.filter((_, j) => j !== i))}>
                      {t('common.remove')}
                    </button>
                  </li>
                ))}
              </ul>
              <div className="flex gap-2">
                <input
                  id="condition-draft"
                  className="input"
                  value={conditionDraft}
                  onChange={(e) => setConditionDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault()
                      addCondition()
                    }
                  }}
                />
                <button type="button" className="btn" onClick={addCondition}>
                  {t('decision.addCondition')}
                </button>
              </div>
            </div>
          )}

          {extra === 'deviations' && (
            <fieldset className="space-y-2">
              <legend className="label">{t('decision.deviations')}</legend>
              <ul className="list-disc pl-5 text-sm" data-testid="deviations-list">
                {deviations.map((d, i) => (
                  <li key={i}>
                    {d.clause}: {d.expected} → {d.observed} ({enumLabel(t, 'severity', d.severity)}){' '}
                    <button type="button" className="text-xs text-red-700 underline" onClick={() => setDeviations(deviations.filter((_, j) => j !== i))}>
                      {t('common.remove')}
                    </button>
                  </li>
                ))}
              </ul>
              <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
                <input className="input" aria-label={t('decision.devClause')} placeholder={t('decision.devClause')} value={devDraft.clause} onChange={(e) => setDevDraft({ ...devDraft, clause: e.target.value })} />
                <input className="input" aria-label={t('decision.devExpected')} placeholder={t('decision.devExpected')} value={devDraft.expected} onChange={(e) => setDevDraft({ ...devDraft, expected: e.target.value })} />
                <input className="input" aria-label={t('decision.devObserved')} placeholder={t('decision.devObserved')} value={devDraft.observed} onChange={(e) => setDevDraft({ ...devDraft, observed: e.target.value })} />
                <select className="input" aria-label={t('decision.devSeverity')} value={devDraft.severity} onChange={(e) => setDevDraft({ ...devDraft, severity: e.target.value as Deviation['severity'] })}>
                  <option value="MINOR">{t('severity.MINOR')}</option>
                  <option value="MAJOR">{t('severity.MAJOR')}</option>
                </select>
                <button type="button" className="btn" onClick={addDeviation}>
                  {t('decision.addDeviation')}
                </button>
              </div>
            </fieldset>
          )}

          <ErrorBanner error={error} />
          <button type="button" className="btn btn-primary" disabled={!canSubmit} onClick={() => void submit()} data-testid="submit-decision">
            {t('decision.submit')}
          </button>
          {decision && !gateOk && <p className="text-xs text-red-700">{t('rationale.blocked', { min: MIN_RATIONALE_LENGTH })}</p>}
        </section>
      )}
    </article>
  )
}

export default HandoverCard
