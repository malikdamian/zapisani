export const ACCEPTED_FILE_TYPES = ['application/pdf', 'image/jpeg', 'image/png', 'image/webp']
export const MAX_FILE_SIZE = 10 * 1024 * 1024

/** A quick check before upload; the server checks the content itself. */
export function fileProblem(file: File): 'tooBig' | 'wrongType' | null {
  if (file.size > MAX_FILE_SIZE) return 'tooBig'
  // Some systems give no type; the server decides then.
  if (file.type && !ACCEPTED_FILE_TYPES.includes(file.type)) return 'wrongType'
  return null
}

/** "PDF", "JPG", … for the label next to a file name. */
export function fileKind(contentType: string): string {
  return contentType === 'application/pdf'
    ? 'PDF'
    : contentType.replace('image/', '').replace('jpeg', 'jpg').toUpperCase()
}
