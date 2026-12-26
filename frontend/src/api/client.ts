/**
 * The fetch function used by the generated API client (see orval.config.ts).
 *
 * The SPA and the API share one origin, so the Django session cookie is sent automatically.
 * Unsafe requests carry the CSRF token from the `csrftoken` cookie in the `X-CSRFToken` header.
 */
import { lockDevice } from '../auth/deviceLock'
import i18n from '../i18n'
import { ApiError, CSRF_COOKIE, parseBody, readCookie, SAFE_METHODS } from './http'

export { ApiError, apiErrorMessages, parseBody, readCookie } from './http'
export type { ApiErrorMessages } from './http'

// Used by orval as the error type of the generated hooks. orval passes the error body type,
// but every failed request throws ApiError.
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export type ErrorType<_Body> = ApiError

export async function csrfToken(): Promise<string | undefined> {
  if (!readCookie(CSRF_COOKIE)) {
    // Django sets the cookie in this response.
    await fetch('/api/auth/csrf/', { credentials: 'same-origin' })
  }
  return readCookie(CSRF_COOKIE)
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
