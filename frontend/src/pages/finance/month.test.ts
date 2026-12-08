import { describe, expect, it } from 'vitest'

import { currentMonth, isMonth, monthFromParams, shiftMonth } from './month'

describe('shiftMonth', () => {
  it('moves across years', () => {
    expect(shiftMonth('2026-12', 1)).toBe('2027-01')
    expect(shiftMonth('2026-01', -1)).toBe('2025-12')
  })
})

describe('monthFromParams', () => {
  const now = new Date('2026-12-31T23:30:00Z')

  it('reads YYYY-MM and falls back to the current month in Warsaw', () => {
    expect(monthFromParams(new URLSearchParams('month=2026-05'), now)).toBe('2026-05')
    expect(monthFromParams(new URLSearchParams('month=2026-13'), now)).toBe('2027-01')
    expect(monthFromParams(new URLSearchParams(), now)).toBe(currentMonth(now))
    expect(isMonth('2026-5')).toBe(false)
  })
})
