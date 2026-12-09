import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { useAuth } from './AuthContext'
import { ErrorBanner } from '../shared/ui'
import LanguageSwitcher from '../i18n/LanguageSwitcher'

// Seeded development accounts (AUTH_MODE=dev). Role labels come from i18n.
const DEV_USERS: { email: string; role: string }[] = [
  { email: 'applicant@example.lk', role: 'APPLICANT' },
  { email: 'architect@example.lk', role: 'APPLICANT' },
  { email: 'ds.officer@example.lk', role: 'DS_LAND_OFFICER' },
  { email: 'la.tech@example.lk', role: 'LA_TECHNICAL_OFFICER' },
  { email: 'la.auth@example.lk', role: 'LA_AUTHORISED_OFFICER' },
  { email: 'uda.director@example.lk', role: 'UDA_DIRECTOR' },
  { email: 'coc.inspector@example.lk', role: 'COC_INSPECTOR' },
  { email: 'la.admin@example.lk', role: 'LA_RULESET_ADMIN' },
]

export default function LoginScreen() {
  const { t } = useTranslation()
  const { loginDev } = useAuth()
  const [email, setEmail] = useState(DEV_USERS[0].email)
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const [googleNote, setGoogleNote] = useState(false)

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await loginDev(email)
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto mt-16 max-w-md space-y-4">
      <div className="flex justify-end">
        <LanguageSwitcher />
      </div>
      <form onSubmit={onSubmit} className="card space-y-4" data-testid="login-form">
        <h1 className="text-xl font-semibold">{t('app.title')}</h1>
        <p className="text-sm text-slate-600">{t('auth.intro')}</p>

        <button type="button" className="btn w-full" onClick={() => setGoogleNote(true)} data-testid="google-login">
          {t('auth.google')}
        </button>
        {googleNote && <p className="text-xs text-amber-700">{t('auth.googleStub')}</p>}

        <hr />
        <p className="text-xs font-semibold uppercase text-slate-500">{t('auth.devMode')}</p>
        <div>
          <label className="label" htmlFor="dev-user">
            {t('auth.devUser')}
          </label>
          <select id="dev-user" className="input" value={email} onChange={(e) => setEmail(e.target.value)}>
            {DEV_USERS.map((u) => (
              <option key={u.email} value={u.email}>
                {u.email} — {t(`role.${u.role}`)}
              </option>
            ))}
          </select>
        </div>
        <ErrorBanner error={error} />
        <button type="submit" className="btn btn-primary w-full" disabled={busy} data-testid="login-submit">
          {t('auth.signIn')}
        </button>
      </form>
    </div>
  )
}
