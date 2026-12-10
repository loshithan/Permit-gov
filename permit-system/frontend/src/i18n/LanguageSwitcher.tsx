import { useTranslation } from 'react-i18next'
import { LANGUAGES } from './index'

export default function LanguageSwitcher() {
  const { t, i18n } = useTranslation()
  return (
    <div role="group" aria-label={t('lang.label')} className="inline-flex overflow-hidden rounded-md border border-slate-300">
      {LANGUAGES.map((lng) => (
        <button
          key={lng}
          type="button"
          data-testid={`lang-${lng}`}
          aria-pressed={i18n.language === lng}
          onClick={() => void i18n.changeLanguage(lng)}
          className={`px-2 py-1 text-sm ${i18n.language === lng ? 'bg-blue-700 text-white' : 'bg-white text-slate-700 hover:bg-slate-50'}`}
        >
          {t(`lang.${lng}`)}
        </button>
      ))}
    </div>
  )
}
