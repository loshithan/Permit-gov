import { useState, type ComponentType } from 'react'
import { useTranslation } from 'react-i18next'
import type { Role } from './api/types'
import { AuthProvider, useAuth } from './auth/AuthContext'
import LoginScreen from './auth/LoginScreen'
import LanguageSwitcher from './i18n/LanguageSwitcher'
import PortalHome from './portal/PortalHome'
import RuleSetConsole from './admin/RuleSetConsole'
import ClearancePortal from './workbenches/ClearancePortal'
import CocInspectorWorkbench from './workbenches/CocInspectorWorkbench'
import DsLandOfficerWorkbench from './workbenches/DsLandOfficerWorkbench'
import LaAuthorisedWorkbench from './workbenches/LaAuthorisedWorkbench'
import LaTechnicalWorkbench from './workbenches/LaTechnicalWorkbench'
import UdaCommitteeWorkbench from './workbenches/UdaCommitteeWorkbench'

interface Screen {
  id: string
  labelKey: string
  Component: ComponentType
}

// Role -> screens available to that role. The backend enforces RBAC; this only decides what to render.
const SCREENS: Record<Role, Screen[]> = {
  APPLICANT: [{ id: 'portal', labelKey: 'nav.portal', Component: PortalHome }],
  DS_LAND_OFFICER: [{ id: 'ds', labelKey: 'nav.ds', Component: DsLandOfficerWorkbench }],
  LA_TECHNICAL_OFFICER: [{ id: 'tech', labelKey: 'nav.tech', Component: LaTechnicalWorkbench }],
  LA_AUTHORISED_OFFICER: [{ id: 'authorised', labelKey: 'nav.authorised', Component: LaAuthorisedWorkbench }],
  UDA_DIRECTOR: [{ id: 'uda', labelKey: 'nav.uda', Component: UdaCommitteeWorkbench }],
  COC_INSPECTOR: [{ id: 'coc', labelKey: 'nav.coc', Component: CocInspectorWorkbench }],
  LA_RULESET_ADMIN: [{ id: 'admin', labelKey: 'nav.admin', Component: RuleSetConsole }],
}

function Shell() {
  const { t } = useTranslation()
  const { user, ready, logout } = useAuth()
  const [activeId, setActiveId] = useState<string | null>(null)

  if (!ready) return <p className="p-6 text-sm text-slate-500">{t('common.loading')}</p>
  if (!user) return <LoginScreen />

  const screens = SCREENS[user.role] ?? []
  const active = screens.find((s) => s.id === activeId) ?? screens[0]
  const Active = active?.Component

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-3 px-4 py-2">
          <span className="font-semibold">{t('app.title')}</span>
          <nav className="flex gap-2">
            {screens.map((s) => (
              <button
                key={s.id}
                type="button"
                onClick={() => setActiveId(s.id)}
                className={`rounded px-2 py-1 text-sm ${s.id === active?.id ? 'bg-blue-50 font-semibold text-blue-800' : 'text-slate-600'}`}
              >
                {t(s.labelKey)}
              </button>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm">
            <span data-testid="current-user">
              {user.name} · {t(`role.${user.role}`, { defaultValue: user.role })}
            </span>
            <LanguageSwitcher />
            <button type="button" className="btn" onClick={logout} data-testid="logout">
              {t('auth.signOut')}
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl p-4">{Active ? <Active /> : <p>{t('error.noScreens')}</p>}</main>
    </div>
  )
}

export default function App() {
  // Token-based external agency page lives outside the login flow: /clearance/<token>
  const match = /^\/clearance\/([^/]+)\/?$/.exec(window.location.pathname)
  if (match) return <ClearancePortal token={decodeURIComponent(match[1])} />
  return (
    <AuthProvider>
      <Shell />
    </AuthProvider>
  )
}
