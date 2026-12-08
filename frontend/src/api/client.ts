/**
 * The fetch function used by the generated API client (see orval.config.ts).
 *
 * The SPA and the API share one origin, so the Django session cookie is sent automatically.
 * Unsafe requests carry the CSRF token from the `csrftoken` cookie in the `X-CSRFToken` header.
 */
import i18n from '../i18n'

const CSRF_COOKIE = 'csrftoken'
const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS'])

/** A response with an error status. `data` holds the parsed body, e.g. `{ detail: '...' }`. */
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

async function csrfToken(): Promise<string | undefined> {
  if (!readCookie(CSRF_COOKIE)) {
    // Django sets the cookie in this response.
    await fetch('/api/auth/csrf/', { credentials: 'same-origin' })
  }
  return readCookie(CSRF_COOKIE)
}

async function parseBody(response: Response): Promise<unknown> {
  const text = await response.text()
  if (!text) return undefined
  if (response.headers.get('Content-Type')?.includes('application/json')) {
    return JSON.parse(text)
  }
  return text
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
  if (!response.ok) throw new ApiError(response.status, data)
  return data as T
}

export type ApiErrorMessages = {
  /** `detail` or `non_field_errors`: a message about the whole request. */
  message?: string
  /** Messages per field, e.g. `{ password: 'This password is too common.' }`. */
  fields: Record<string, string>
}

/** Reads the messages from a DRF error body. The backend translates them already. */
export function apiErrorMessages(error: unknown): ApiErrorMessages {
  const result: ApiErrorMessages = { fields: {} }
  if (!(error instanceof ApiError) || typeof error.data !== 'object' || error.data === null) {
    return result
  }
  for (const [key, value] of Object.entries(error.data)) {
    const text = Array.isArray(value) ? value.join(' ') : typeof value === 'string' ? value : ''
    if (!text) continue
    if (key === 'detail' || key === 'non_field_errors') result.message = text
    else result.fields[key] = text
  }
  return result
}
