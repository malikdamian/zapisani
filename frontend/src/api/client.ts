/**
 * The fetch function used by the generated API client (see orval.config.ts).
 *
 * The SPA and the API share one origin, so the Django session cookie is sent automatically.
 * Unsafe requests carry the CSRF token from the `csrftoken` cookie in the `X-CSRFToken` header.
 */
import { lockDevice } from '../auth/deviceLock'
import i18n from '../i18n'

const CSRF_COOKIE = 'csrftoken'
const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS'])

export class ApiError extends Error {
  readonly status: number
  readonly data: unknown

  constructor(status: number, data: unknown) {
    super(`API request failed with status ${status}`)
    this.name = 'ApiError'
    this.status = status
    this.data = data
  }
}

// Used by orval as the error type of the generated hooks. orval passes the error body type,
// but every failed request throws ApiError.
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export type ErrorType<_Body> = ApiError

export function readCookie(name: string, cookies: string = document.cookie): string | undefined {
  for (const cookie of cookies.split(';')) {
    const [key, ...value] = cookie.trim().split('=')
    if (key === name) return decodeURIComponent(value.join('='))
  }
  return undefined
}

export async function csrfToken(): Promise<string | undefined> {
  if (!readCookie(CSRF_COOKIE)) {
    // Django sets the cookie in this response.
    await fetch('/api/auth/csrf/', { credentials: 'same-origin' })
  }
  return readCookie(CSRF_COOKIE)
}

export async function parseBody(response: Response): Promise<unknown> {
  const text = await response.text()
  if (!text) return undefined
  if (response.headers.get('Content-Type')?.includes('application/json')) {
    return JSON.parse(text)
  }
  return text
}

/** For every failed response. 423: the device is locked to a client's form (ADR 014). */
export function failedRequest(status: number, data: unknown): ApiError {
  if (status === 423) lockDevice()
  return new ApiError(status, data)
}

export async function apiFetch<T>(url: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method ?? 'GET').toUpperCase()
  const headers = new Headers(options.headers)
  headers.set('Accept', 'application/json')
  headers.set('Accept-Language', i18n.language)
  if (!SAFE_METHODS.has(method)) {
    const token = await csrfToken()
    if (token) headers.set('X-CSRFToken', token)
  }

  const response = await fetch(url, { ...options, method, headers, credentials: 'same-origin' })
  const data = await parseBody(response)
  if (!response.ok) throw failedRequest(response.status, data)
  return data as T
}

export type ApiErrorMessages = {
  message?: string
  fields: Record<string, string>
}

/** Reads the messages from a DRF error body. The backend translates them already.
 * Errors of a nested object come under dotted keys, e.g. `invitation.email`. */
export function apiErrorMessages(error: unknown): ApiErrorMessages {
  const result: ApiErrorMessages = { fields: {} }
  if (!(error instanceof ApiError) || typeof error.data !== 'object' || error.data === null) {
    return result
  }
  const read = (data: object, prefix: string) => {
    for (const [key, value] of Object.entries(data)) {
      if (typeof value === 'object' && value !== null && !Array.isArray(value)) {
        read(value as object, `${prefix}${key}.`)
        continue
      }
      const text = Array.isArray(value) ? value.join(' ') : typeof value === 'string' ? value : ''
      if (!text) continue
      if (!prefix && (key === 'detail' || key === 'non_field_errors')) result.message = text
      else result.fields[`${prefix}${key}`] = text
    }
  }
  read(error.data, '')
  return result
}
