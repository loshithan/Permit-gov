import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './en.json'
import si from './si.json'
import ta from './ta.json'

export const LANGUAGES = ['si', 'ta', 'en'] as const
export type Language = (typeof LANGUAGES)[number]
const STORAGE_KEY = 'permit.lang'

function initialLanguage(): Language {
  try {
    const stored = globalThis.localStorage?.getItem(STORAGE_KEY)
    if (stored && (LANGUAGES as readonly string[]).includes(stored)) return stored as Language
  } catch {
    /* ignore */
  }
  return 'en'
}

void i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, si: { translation: si }, ta: { translation: ta } },
  lng: initialLanguage(),
  fallbackLng: 'en',
  supportedLngs: [...LANGUAGES],
  interpolation: { escapeValue: false },
  returnNull: false,
})

i18n.on('languageChanged', (lng) => {
  try {
    globalThis.localStorage?.setItem(STORAGE_KEY, lng)
  } catch {
    /* ignore */
  }
  if (typeof document !== 'undefined') document.documentElement.lang = lng
})

export default i18n
