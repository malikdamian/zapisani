import { describe, expect, it } from 'vitest'

import {
  changeKind,
  changePercent,
  chartPeriod,
  comparisonLabel,
  expensesLink,
  exportYear,
  isMonthInProgress,
  monthCount,
  monthPeriod,
  parsePeriod,
  type Period,
  periodToSearchParams,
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

describe('chartPeriod', () => {
  it('shows the whole year of a month', () => {
    expect(chartPeriod(monthPeriod('2026-11'))).toEqual(yearPeriod('2026'))
  })

  it('shows the months of a range', () => {
    const range: Period = { kind: 'range', start: '2025-11', end: '2026-02' }
    expect(chartPeriod(range)).toBe(range)
  })
})

describe('exportYear', () => {
  it('takes the year of a month or a year', () => {
    expect(exportYear(monthPeriod('2026-11'))).toBe(2026)
    expect(exportYear(yearPeriod('2025'))).toBe(2025)
  })

  it('takes the year of the last month of a range', () => {
    expect(exportYear({ kind: 'range', start: '2025-11', end: '2026-02' })).toBe(2026)
  })
})

describe('expensesLink', () => {
  it('opens Koszty for one month', () => {
    expect(expensesLink(monthPeriod('2026-11'), 'g:3')).toBe(
      '/finance/expenses?month=2026-11&category=g%3A3',
    )
  })

  it('opens Koszty for a range', () => {
    expect(expensesLink(yearPeriod('2026'), 'c:12')).toBe(
      '/finance/expenses?month=2026-01&until=2026-12&category=c%3A12',
    )
  })
})

describe('changePercent', () => {
  it('compares with a year earlier', () => {
    expect(changePercent('120.00', '100.00')).toBe(20)
    expect(changePercent('-50.00', '-100.00')).toBe(50)
  })

  it('has nothing to compare with zero', () => {
    expect(changePercent('120.00', '0.00')).toBeNull()
  })
})

describe('comparisonLabel', () => {
  it('names whole months, or the days of a period in progress', () => {
    expect(comparisonLabel({ start: '2026-10', end: '2026-10', until: null })).toBe(
      'październik 2026',
    )
    expect(comparisonLabel({ start: '2026-11', end: '2026-11', until: '2026-11-10' })).toBe(
      '1–10 listopada 2026',
    )
  })
})

describe('isMonthInProgress', () => {
  const summary = (start: string, until: string | null) =>
    ({ start, end: '2026-12', until }) as Parameters<typeof isMonthInProgress>[0]

  it('is true when every counted day is in the current month', () => {
    expect(isMonthInProgress(summary('2026-12', '2026-12-10'))).toBe(true)
  })

  it('is false for a finished period and for a year in progress', () => {
    expect(isMonthInProgress(summary('2026-12', null))).toBe(false)
    expect(isMonthInProgress(summary('2026-01', '2026-12-10'))).toBe(false)
  })
})
