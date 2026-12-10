import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { devToken, onUnauthorized, setAuthToken } from '../api/client'
import { endpoints } from '../api/endpoints'
import type { Me } from '../api/types'

const STORAGE_KEY = 'permit.session'

interface AuthState {
  user: Me | null
  ready: boolean
  /** Dev mode login: Bearer dev:<email>. */
  loginDev: (email: string) => Promise<void>
  /** Real mode login: Bearer <Google ID token>. */
  loginWithToken: (token: string) => Promise<void>
  logout: () => void
}

const AuthContext = createContext<AuthState | null>(null)

function readStored(): string | null {
  try {
    return globalThis.sessionStorage?.getItem(STORAGE_KEY) ?? null
  } catch {
    return null
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Me | null>(null)
  const [ready, setReady] = useState(() => !readStored())

  const logout = useCallback(() => {
    setAuthToken(null)
    try {
      globalThis.sessionStorage?.removeItem(STORAGE_KEY)
    } catch {
      /* ignore */
    }
    setUser(null)
  }, [])

  const loginWithToken = useCallback(async (token: string) => {
    setAuthToken(token)
    try {
      const me = await endpoints.me()
      globalThis.sessionStorage?.setItem(STORAGE_KEY, token)
      setUser(me)
    } catch (e) {
      setAuthToken(null)
      throw e
    }
  }, [])

  const loginDev = useCallback((email: string) => loginWithToken(devToken(email.trim())), [loginWithToken])

  useEffect(() => {
    onUnauthorized(logout)
    return () => onUnauthorized(null)
  }, [logout])

  useEffect(() => {
    const stored = readStored()
    if (!stored) return
    // eslint-disable-next-line react-hooks/set-state-in-effect -- async session restore; state is set after awaiting /me
    loginWithToken(stored)
      .catch(() => undefined)
      .finally(() => setReady(true))
  }, [loginWithToken])

  const value = useMemo(
    () => ({ user, ready, loginDev, loginWithToken, logout }),
    [user, ready, loginDev, loginWithToken, logout],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within AuthProvider')
  return ctx
}
