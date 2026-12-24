import { useMutation } from '@tanstack/react-query'

import i18n from '../i18n'
import { csrfToken, failedRequest, parseBody } from './client'

/** The file name from a Content-Disposition header, in either of the forms Django writes. */
export function fileNameFromHeader(header: string | null, fallback: string): string {
  const encoded = header && /filename\*=utf-8''([^;]+)/i.exec(header)
  if (encoded) return decodeURIComponent(encoded[1])
  const plain = header && /filename="([^"]+)"/i.exec(header)
  return plain ? plain[1] : fallback
}

/**
 * Saves a file the API returns. The generated client reads every response as text, which
 * breaks binary files such as XLSX, so files are fetched here. ``body`` sends a POST, e.g. an
 * uploaded file the response is made from.
 */
export async function downloadFile(url: string, body?: FormData): Promise<void> {
  const headers = new Headers({ 'Accept-Language': i18n.language })
  if (body) {
    const token = await csrfToken()
    if (token) headers.set('X-CSRFToken', token)
  }
  const response = await fetch(url, {
    method: body ? 'POST' : 'GET',
    body,
    credentials: 'same-origin',
    headers,
  })
  if (!response.ok) throw failedRequest(response.status, await parseBody(response))

  const href = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = href
  link.download = fileNameFromHeader(response.headers.get('Content-Disposition'), 'export')
  document.body.append(link)
  link.click()
  link.remove()
  // Some browsers read the file after click() returns.
  setTimeout(() => URL.revokeObjectURL(href), 10_000)
}

/** Downloads a file; a failed download shows the usual error notification. */
export function useDownload() {
  return useMutation({ mutationFn: (url: string) => downloadFile(url) })
}

/** Downloads a file made from an upload, e.g. a list read from an imported file. */
export function useUploadDownload() {
  return useMutation({
    mutationFn: ({ url, body }: { url: string; body: FormData }) => downloadFile(url, body),
  })
}
