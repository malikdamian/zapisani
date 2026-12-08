import { describe, expect, it } from 'vitest'

import { safeNextPath } from './safeNextPath'

describe('safeNextPath', () => {
  it('keeps paths inside the app', () => {
    expect(safeNextPath('/team?tab=invited')).toBe('/team?tab=invited')
  })

  it.each([
    null,
    undefined,
    '',
    'team',
    'https://evil.example',
    '//evil.example',
    '/\\evil.example',
  ])('goes to the start page instead of %j', (next) => {
    expect(safeNextPath(next)).toBe('/')
  })
})
