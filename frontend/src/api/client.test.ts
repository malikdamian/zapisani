import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, apiErrorMessages, apiFetch, readCookie } from './client'

function jsonResponse(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('readCookie', () => {
  it('reads a cookie by name', () => {
    expect(readCookie('csrftoken', 'sessionid=1; csrftoken=abc%3D')).toBe('abc=')
    expect(readCookie('csrftoken', 'sessionid=1')).toBeUndefined()
  })
})

describe('apiFetch', () => {
  const fetchMock = vi.fn<typeof fetch>()
  const browserDocument = { cookie: 'csrftoken=token-1' }

  beforeEach(() => {
    browserDocument.cookie = 'csrftoken=token-1'
    vi.stubGlobal('fetch', fetchMock)
    vi.stubGlobal('document', browserDocument)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    fetchMock.mockReset()
  })

  const sentHeaders = (call: number) => new Headers(fetchMock.mock.calls[call][1]?.headers)

  it('sends the session cookie, the CSRF token and the language with unsafe requests', async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { id: 1 }))

    await expect(apiFetch('/api/auth/login/', { method: 'POST', body: '{}' })).resolves.toEqual({
      id: 1,
    })

    expect(fetchMock.mock.calls[0][1]?.credentials).toBe('same-origin')
    expect(sentHeaders(0).get('X-CSRFToken')).toBe('token-1')
    expect(sentHeaders(0).get('Accept-Language')).toBe('pl')
  })

  it('does not send the CSRF token with GET requests', async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, {}))

    await apiFetch('/api/auth/me/')

    expect(sentHeaders(0).has('X-CSRFToken')).toBe(false)
  })

  it('gets a CSRF cookie first when there is none', async () => {
    browserDocument.cookie = ''
    fetchMock.mockImplementation(async (url) => {
      if (url === '/api/auth/csrf/') browserDocument.cookie = 'csrftoken=fresh'
      return new Response(null, { status: 204 })
    })

    await expect(apiFetch('/api/auth/logout/', { method: 'POST' })).resolves.toBeUndefined()

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      '/api/auth/csrf/',
      '/api/auth/logout/',
    ])
    expect(sentHeaders(1).get('X-CSRFToken')).toBe('fresh')
  })

  it('throws ApiError with the response body', async () => {
    fetchMock.mockResolvedValue(jsonResponse(400, { detail: 'Nieprawidłowy e-mail lub hasło.' }))

    const error = await apiFetch('/api/auth/login/', { method: 'POST' }).catch((e: unknown) => e)

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status: 400 })
    expect(apiErrorMessages(error).message).toBe('Nieprawidłowy e-mail lub hasło.')
  })
})

describe('apiErrorMessages', () => {
  it('separates field errors from errors about the whole request', () => {
    const error = new ApiError(400, {
      non_field_errors: ['Ten link wygasł.'],
      password: ['Hasło jest za krótkie.', 'Hasło jest zbyt proste.'],
    })

    expect(apiErrorMessages(error)).toEqual({
      message: 'Ten link wygasł.',
      fields: { password: 'Hasło jest za krótkie. Hasło jest zbyt proste.' },
    })
  })

  it('reads the errors of a nested object under dotted keys', () => {
    const error = new ApiError(400, { invitation: { email: ['To konto jest nieaktywne.'] } })

    expect(apiErrorMessages(error)).toEqual({
      fields: { 'invitation.email': 'To konto jest nieaktywne.' },
    })
  })

  it('has no messages for network errors', () => {
    expect(apiErrorMessages(new TypeError('Failed to fetch'))).toEqual({ fields: {} })
  })
})
