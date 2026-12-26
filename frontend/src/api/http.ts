/** What the staff app and the public booking page share for calling the API. */

export const CSRF_COOKIE = 'csrftoken'
export const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS'])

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

export function readCookie(name: string, cookies: string = document.cookie): string | undefined {
  for (const cookie of cookies.split(';')) {
    const [key, ...value] = cookie.trim().split('=')
    if (key === name) return decodeURIComponent(value.join('='))
  }
  return undefined
}

export async function parseBody(response: Response): Promise<unknown> {
  const text = await response.text()
  if (!text) return undefined
  if (response.headers.get('Content-Type')?.includes('application/json')) {
    return JSON.parse(text)
  }
  return text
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
