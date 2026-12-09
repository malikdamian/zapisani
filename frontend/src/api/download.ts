import { useMutation } from '@tanstack/react-query'

import i18n from '../i18n'
import { ApiError, parseBody } from './client'

/** The file name from a Content-Disposition header, in either of the forms Django writes. */
export function fileNameFromHeader(header: string | null, fallback: string): string {
  const encoded = header && /filename\*=utf-8''([^;]+)/i.exec(header)
  if (encoded) return decodeURIComponent(encoded[1])
  const plain = header && /filename="([^"]+)"/i.exec(header)
  return plain ? plain[1] : fallback
}

/**
 * Saves a file the API returns. The generated client reads every response as text, which
 * breaks binary files such as XLSX, so files are fetched here.
 */
export async function downloadFile(url: string): Promise<void> {
  const response = await fetch(url, {
    credentials: 'same-origin',
    headers: { 'Accept-Language': i18n.language },
  })
  if (!response.ok) throw new ApiError(response.status, await parseBody(response))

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
  return useMutation({ mutationFn: downloadFile })
}
