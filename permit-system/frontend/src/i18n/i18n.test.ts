import fs from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'
import en from './en.json'
import si from './si.json'
import ta from './ta.json'

type Json = { [k: string]: string | Json }

function flatten(obj: Json, prefix = ''): Record<string, string> {
  const out: Record<string, string> = {}
  for (const [k, v] of Object.entries(obj)) {
    const key = prefix ? `${prefix}.${k}` : k
    if (typeof v === 'string') out[key] = v
    else Object.assign(out, flatten(v, key))
  }
  return out
}

const bundles = { en: flatten(en as Json), si: flatten(si as Json), ta: flatten(ta as Json) }
const placeholders = (s: string) => (s.match(/\{\{\s*\w+\s*\}\}/g) ?? []).map((p) => p.replace(/\s/g, '')).sort()

describe('i18n bundles', () => {
  it('have identical key sets in en, si and ta', () => {
    const base = Object.keys(bundles.en).sort()
    expect(Object.keys(bundles.si).sort()).toEqual(base)
    expect(Object.keys(bundles.ta).sort()).toEqual(base)
  })

  it.each(['en', 'si', 'ta'] as const)('%s has no empty values', (lng) => {
    const empty = Object.entries(bundles[lng]).filter(([, v]) => v.trim() === '')
    expect(empty).toEqual([])
  })

  it('keeps interpolation placeholders consistent across languages', () => {
    for (const [key, value] of Object.entries(bundles.en)) {
      expect(placeholders(bundles.si[key]), `si:${key}`).toEqual(placeholders(value))
      expect(placeholders(bundles.ta[key]), `ta:${key}`).toEqual(placeholders(value))
    }
  })

  it('si and ta values are actually translated (use their own script)', () => {
    // Skip proper nouns/abbreviations that legitimately stay Latin, e.g. "Google", "PDF".
    const latinOnly = (s: string) => [...s].every((ch) => ch.charCodeAt(0) <= 0x24f || '…—'.includes(ch))
    const check = (b: Record<string, string>) =>
      Object.entries(b).filter(([k, v]) => !k.startsWith('lang.') && latinOnly(v) && !/^(Google|PDF)/.test(v))
    const untranslatedSi = check(bundles.si)
    const untranslatedTa = check(bundles.ta)
    expect(untranslatedSi).toEqual([])
    expect(untranslatedTa).toEqual([])
  })

  it('defines every statically referenced t("...") key in the source tree', () => {
    const root = path.resolve(__dirname, '..')
    const files: string[] = []
    const walk = (dir: string) => {
      for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
        const p = path.join(dir, e.name)
        if (e.isDirectory()) walk(p)
        else if (/\.tsx?$/.test(e.name) && !/\.test\.tsx?$/.test(e.name)) files.push(p)
      }
    }
    walk(root)
    const missing: string[] = []
    for (const f of files) {
      const src = fs.readFileSync(f, 'utf8')
      for (const m of src.matchAll(/\bt\(\s*'([A-Za-z0-9_.]+)'/g)) {
        if (!(m[1] in bundles.en)) missing.push(`${path.relative(root, f)}: ${m[1]}`)
      }
      for (const m of src.matchAll(/labelKey: '([A-Za-z0-9_.]+)'/g)) {
        if (!(m[1] in bundles.en)) missing.push(`${path.relative(root, f)}: ${m[1]}`)
      }
    }
    expect(missing).toEqual([])
  })
})
