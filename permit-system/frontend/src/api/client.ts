// Typed fetch wrapper. Base path /api/v1 (proxied to the backend by the Vite dev server).
// Auth: `Authorization: Bearer dev:<email>` in dev mode, or `Bearer <Google ID token>` in real mode.

export const API_BASE = '/api/v1'

export class ApiError extends Error {
  status: number
  code?: string
  constructor(status: number, message: string, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

let authToken: string | null = null
let unauthorizedHandler: (() => void) | null = null

export function setAuthToken(token: string | null) {
  authToken = token
}
export function devToken(email: string) {
  return `dev:${email}`
}
export function onUnauthorized(fn: (() => void) | null) {
  unauthorizedHandler = fn
}

function parseError(status: number, body: unknown, fallback: string): ApiError {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === 'string') return new ApiError(status, detail)
    if (detail && typeof detail === 'object' && 'message' in detail) {
      const d = detail as { code?: string; message?: string }
      return new ApiError(status, d.message ?? fallback, d.code)
    }
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0] as { msg?: string }
      return new ApiError(status, first.msg ?? fallback)
    }
  }
  return new ApiError(status, fallback)
}

async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  opts: { auth?: boolean } = {},
): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (opts.auth !== false && authToken) headers.Authorization = `Bearer ${authToken}`
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
  let parsed: unknown = null
  const text = await res.text()
  if (text) {
    try {
      parsed = JSON.parse(text)
    } catch {
      parsed = null
    }
  }
  if (!res.ok) {
    if (res.status === 401 && unauthorizedHandler && opts.auth !== false) unauthorizedHandler()
    throw parseError(res.status, parsed, res.statusText || `HTTP ${res.status}`)
  }
  return parsed as T
}

export const api = {
  get: <T>(path: string, opts?: { auth?: boolean }) => request<T>('GET', path, undefined, opts),
  post: <T>(path: string, body?: unknown, opts?: { auth?: boolean }) =>
    request<T>('POST', path, body ?? {}, opts),
}

export function newIdempotencyKey(): string {
  return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

export function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(reader.error)
    reader.onload = () => {
      const result = String(reader.result)
      resolve(result.slice(result.indexOf(',') + 1))
    }
    reader.readAsDataURL(file)
  })
}
