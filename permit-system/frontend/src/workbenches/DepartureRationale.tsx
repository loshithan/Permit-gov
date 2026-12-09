import { useTranslation } from 'react-i18next'

/**
 * Mandatory departure-rationale gate (constitution principle I).
 * A written rationale of at least MIN_RATIONALE_LENGTH characters is required when the officer's
 * decision differs from the agent recommendation, or when the decision is a rejection/refusal.
 * Used by every officer workbench through HandoverCard.
 */
export const MIN_RATIONALE_LENGTH = 10

const REJECTION_DECISIONS = new Set(['REJECT', 'REJECT_RENEWAL', 'REFUSE_ENTITLEMENT', 'REFUSE_COC'])

const norm = (s: string | null | undefined) => (s ?? '').trim().toUpperCase()

export function isDeparture(decision: string | null | undefined, recommendation: string | null | undefined): boolean {
  return !!decision && norm(decision) !== norm(recommendation)
}

export function requiresRationale(decision: string | null | undefined, recommendation: string | null | undefined): boolean {
  if (!decision) return false
  return isDeparture(decision, recommendation) || REJECTION_DECISIONS.has(norm(decision))
}

export function isRationaleValid(rationale: string): boolean {
  return rationale.trim().length >= MIN_RATIONALE_LENGTH
}

/** True when the decision may be submitted as far as the rationale gate is concerned. */
export function rationaleGateSatisfied(
  decision: string | null | undefined,
  recommendation: string | null | undefined,
  rationale: string,
): boolean {
  if (!decision) return false
  return !requiresRationale(decision, recommendation) || isRationaleValid(rationale)
}

interface Props {
  decision: string
  recommendation: string
  value: string
  onChange: (v: string) => void
}

export function DepartureRationale({ decision, recommendation, value, onChange }: Props) {
  const { t } = useTranslation()
  const required = requiresRationale(decision, recommendation)
  const invalid = required && !isRationaleValid(value)
  const reasonKey = isDeparture(decision, recommendation) ? 'rationale.reasonDeparture' : 'rationale.reasonRejection'
  return (
    <div data-testid="departure-rationale">
      <label className="label" htmlFor="rationale">
        {required ? t('rationale.labelRequired') : t('rationale.labelOptional')}
      </label>
      {required && <p className="mb-1 text-xs text-amber-700">{t(reasonKey)}</p>}
      <textarea
        id="rationale"
        className={`input min-h-24 ${invalid ? 'border-red-500' : ''}`}
        value={value}
        aria-required={required}
        aria-invalid={invalid}
        onChange={(e) => onChange(e.target.value)}
      />
      {required && (
        <p className={`mt-1 text-xs ${invalid ? 'text-red-700' : 'text-slate-500'}`} data-testid="rationale-counter">
          {t('rationale.minChars', { min: MIN_RATIONALE_LENGTH, current: value.trim().length })}
        </p>
      )}
    </div>
  )
}
