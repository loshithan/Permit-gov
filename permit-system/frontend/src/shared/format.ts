import type { TFunction } from 'i18next'
import { ApiError } from '../api/client'

/** Localised label for an API enum value; falls back to the raw value when no translation exists. */
export function enumLabel(t: TFunction, ns: string, value: string | null | undefined): string {
  if (!value) return ''
  return t(`${ns}.${value}`, { defaultValue: value })
}

export function errorMessage(t: TFunction, e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 409) return t('error.stale')
    if (e.status === 403) return t('error.forbidden')
    if (e.status === 0) return t('error.network')
    return e.message
  }
  if (e instanceof TypeError) return t('error.network')
  return e instanceof Error ? e.message : t('error.generic')
}

export function formatDateTime(iso: string | null | undefined, lang: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString(lang === 'si' ? 'si-LK' : lang === 'ta' ? 'ta-LK' : 'en-GB')
}

export function daysUntil(iso: string | null | undefined, now = Date.now()): number | null {
  if (!iso) return null
  const ts = new Date(iso).getTime()
  if (Number.isNaN(ts)) return null
  return Math.ceil((ts - now) / 86_400_000)
}

export function formatPercent(score: number): string {
  return `${Math.round(score * 100)}%`
}
