/** The fetch function of the page's own API client (see orval.config.ts). */
import { ApiError, CSRF_COOKIE, parseBody, readCookie, SAFE_METHODS } from '../../src/api/http'

export { ApiError, apiErrorMessages } from '../../src/api/http'

// Used by orval as the error type of the generated hooks. orval passes the error body type,
// but every failed request throws ApiError.
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export type ErrorType<_Body> = ApiError

/** Django sets the cookie when the page asks who it remembers. */
async function csrfToken(url: string): Promise<string | undefined> {
  if (!readCookie(CSRF_COOKIE)) {
    const salon = /^\/api\/public\/[^/]+\//.exec(url)?.[0]
    await fetch(`${salon}me/`, { credentials: 'same-origin' })
  }
  return readCookie(CSRF_COOKIE)
}

export async function apiFetch<T>(url: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method ?? 'GET').toUpperCase()
  const headers = new Headers(options.headers)
  headers.set('Accept', 'application/json')
  headers.set('Accept-Language', 'pl')
  if (!SAFE_METHODS.has(method)) {
    const token = await csrfToken(url)
    if (token) headers.set('X-CSRFToken', token)
  }
  const response = await fetch(url, { ...options, method, headers, credentials: 'same-origin' })
  const data = await parseBody(response)
  if (!response.ok) throw new ApiError(response.status, data)
  return data as T
}
