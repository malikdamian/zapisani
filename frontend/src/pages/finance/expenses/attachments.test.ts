import { describe, expect, it } from 'vitest'

import { fileKind, fileProblem, MAX_FILE_SIZE } from './attachments'

const file = (type: string, size = 1000) => {
  const result = new File(['x'], 'faktura', { type })
  Object.defineProperty(result, 'size', { value: size })
  return result
}

describe('fileProblem', () => {
  it('accepts invoices and photos up to 10 MB', () => {
    expect(fileProblem(file('application/pdf'))).toBeNull()
    expect(fileProblem(file('image/jpeg', MAX_FILE_SIZE))).toBeNull()
    expect(fileProblem(file(''))).toBeNull()
  })

  it('rejects other types and bigger files', () => {
    expect(fileProblem(file('image/svg+xml'))).toBe('wrongType')
    expect(fileProblem(file('application/pdf', MAX_FILE_SIZE + 1))).toBe('tooBig')
  })
})

describe('fileKind', () => {
  it('names the type briefly', () => {
    expect(fileKind('application/pdf')).toBe('PDF')
    expect(fileKind('image/jpeg')).toBe('JPG')
    expect(fileKind('image/webp')).toBe('WEBP')
  })
})
