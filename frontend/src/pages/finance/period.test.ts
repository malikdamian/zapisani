import { describe, expect, it } from 'vitest'

import {
  changeKind,
  monthCount,
  monthIn,
  monthPeriod,
  parsePeriod,
  type Period,
  periodSearch,
  periodToSearchParams,
  tabPeriod,
  withPeriod,
  yearPeriod,
} from './period'

const NOW = new Date('2026-12-31T23:30:00Z') // already January 1st in Warsaw
const parse = (params: Record<string, string>) => parsePeriod(new URLSearchParams(params), NOW)

describe('parsePeriod', () => {
  it('starts with the current month in Warsaw', () => {
    expect(parse({})).toEqual(monthPeriod('2027-01'))
  })

  it.each<Period>([
    monthPeriod('2026-11'),
    yearPeriod('2025'),
    { kind: 'range', start: '2025-11', end: '2026-02' },
  ])('reads %o back from the address', (period) => {
    expect(parsePeriod(periodToSearchParams(period), NOW)).toEqual(period)
  })

  it('falls back to the current month or year for wrong values', () => {
    expect(parse({ month: '2026-13' })).toEqual(monthPeriod('2027-01'))
    expect(parse({ period: 'year', year: '26' })).toEqual(yearPeriod('2027'))
    expect(parse({ period: 'range', start: '2026-12', end: '2026-11' })).toEqual(
      monthPeriod('2027-01'),
    )
    expect(parse({ period: 'range', start: '2024-01', end: '2027-01' })).toEqual(
      monthPeriod('2027-01'),
    )
  })
})

describe('monthCount', () => {
  it('counts both ends', () => {
    expect(monthCount('2026-11', '2026-11')).toBe(1)
    expect(monthCount('2025-11', '2026-02')).toBe(4)
  })
})

describe('changeKind', () => {
  const range: Period = { kind: 'range', start: '2025-11', end: '2026-03' }

  it('keeps the last month in view', () => {
    expect(changeKind(range, 'month')).toEqual(monthPeriod('2026-03'))
    expect(changeKind(range, 'year')).toEqual(yearPeriod('2026'))
    expect(changeKind(monthPeriod('2026-11'), 'range')).toEqual({
      kind: 'range',
      start: '2026-01',
      end: '2026-11',
    })
  })
})

describe('tabPeriod', () => {
  const range: Period = { kind: 'range', start: '2026-10', end: '2027-03' }

  it('keeps any period for a tab that shows any', () => {
    expect(tabPeriod(range, 'any', NOW)).toBe(range)
  })

  it('shows the current month of a period that lasts, otherwise its last month', () => {
    expect(tabPeriod(range, 'month', NOW)).toEqual(monthPeriod('2027-01'))
    expect(tabPeriod(yearPeriod('2025'), 'month', NOW)).toEqual(monthPeriod('2025-12'))
    expect(monthIn(yearPeriod('2028'), NOW)).toBe('2028-12')
  })
})

describe('withPeriod', () => {
  it('changes only the period', () => {
    const params = new URLSearchParams({ month: '2026-11', category: 'c:12' })

    expect(withPeriod(params, yearPeriod('2026')).toString()).toBe(
      'category=c%3A12&period=year&year=2026',
    )
  })
})

describe('periodSearch', () => {
  const search = (params: Record<string, string>, mode: 'any' | 'month') =>
    periodSearch(new URLSearchParams(params), mode, NOW)

  it('carries the chosen period to another tab, without its other filters', () => {
    expect(search({ month: '2026-11', category: 'c:12' }, 'any')).toBe('?month=2026-11')
    expect(search({ period: 'year', year: '2026' }, 'any')).toBe('?period=year&year=2026')
    expect(search({ period: 'year', year: '2026' }, 'month')).toBe('?month=2026-12')
  })

  it('carries nothing when no period was chosen', () => {
    expect(search({ category: 'c:12' }, 'any')).toBe('')
  })
})
