import { describe, expect, it } from 'vitest'

import { monthPeriod, type Period, yearPeriod } from '../period'
import {
  changePercent,
  chartPeriod,
  comparisonLabel,
  expensesLink,
  exportYear,
  isMonthInProgress,
} from './period'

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

  it('opens Koszty for a year', () => {
    expect(expensesLink(yearPeriod('2026'), 'c:12')).toBe(
      '/finance/expenses?period=year&year=2026&category=c%3A12',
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
