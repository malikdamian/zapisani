import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from './client'
import { downloadFile, fileNameFromHeader } from './download'

describe('fileNameFromHeader', () => {
  it('reads a plain file name', () => {
    expect(fileNameFromHeader('attachment; filename="koszty-2026-11.xlsx"', 'x')).toBe(
      'koszty-2026-11.xlsx',
    )
  })

  it('reads an encoded file name', () => {
    expect(fileNameFromHeader("attachment; filename*=utf-8''zestawienie%20%C5%BC.csv", 'x')).toBe(
      'zestawienie ż.csv',
    )
  })

  it('falls back without a name', () => {
    expect(fileNameFromHeader(null, 'export')).toBe('export')
    expect(fileNameFromHeader('attachment', 'export')).toBe('export')
  })
})

describe('downloadFile', () => {
  const fetchMock = vi.fn<typeof fetch>()
  const link = { href: '', download: '', click: vi.fn(), remove: vi.fn() }
  const append = vi.fn()

  beforeEach(() => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', fetchMock)
    vi.stubGlobal('document', { createElement: () => link, body: { append } })
    vi.stubGlobal('URL', { createObjectURL: () => 'blob:file', revokeObjectURL: vi.fn() })
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
    fetchMock.mockReset()
    link.click.mockReset()
  })

  it('saves the file under the name the server gives', async () => {
    fetchMock.mockResolvedValue(
      new Response('data', {
        headers: { 'Content-Disposition': 'attachment; filename="przychody-2026-11.csv"' },
      }),
    )

    await downloadFile('/api/finance/revenue/export/?file_type=csv')

    expect(fetchMock.mock.calls[0][0]).toBe('/api/finance/revenue/export/?file_type=csv')
    expect(link).toMatchObject({ href: 'blob:file', download: 'przychody-2026-11.csv' })
    expect(link.click).toHaveBeenCalledOnce()
    vi.runAllTimers()
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:file')
  })

  it('posts an upload with the CSRF token', async () => {
    document.cookie = 'csrftoken=token-1'
    fetchMock.mockResolvedValue(
      new Response('data', {
        headers: { 'Content-Disposition': 'attachment; filename="nastepne-wizyty.csv"' },
      }),
    )
    const body = new FormData()

    await downloadFile('/api/clients/import/next-visits/', body)

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('/api/clients/import/next-visits/')
    expect(init).toMatchObject({ method: 'POST', body })
    expect(new Headers(init.headers).get('X-CSRFToken')).toBe('token-1')
    expect(link).toMatchObject({ download: 'nastepne-wizyty.csv' })
  })

  it('throws the error the API returns, and saves nothing', async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Brak uprawnień.' }), {
        status: 403,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const result = downloadFile('/api/finance/expenses/export/')

    await expect(result).rejects.toBeInstanceOf(ApiError)
    await expect(result).rejects.toMatchObject({ status: 403, data: { detail: 'Brak uprawnień.' } })
    expect(link.click).not.toHaveBeenCalled()
  })
})
