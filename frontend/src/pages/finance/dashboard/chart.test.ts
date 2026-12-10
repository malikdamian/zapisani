import { describe, expect, it } from 'vitest'

import type { DashboardMonth } from '../../../api/generated/model'
import { visibleMonths } from './chart'

function month(value: string, revenue = '0.00', previousRevenue = '0.00'): DashboardMonth {
  return {
    month: value,
    revenue,
    expenses: '0.00',
    profit: revenue,
    previous_revenue: previousRevenue,
    previous_expenses: '0.00',
    previous_profit: previousRevenue,
  }
}

const year = [
  month('2026-01'),
  month('2026-02', '0.00', '500.00'),
  month('2026-03'),
  month('2026-04', '100.00'),
  month('2026-05'),
  month('2026-06', '200.00'),
  month('2026-07'),
]
const shown = (rows: DashboardMonth[]) => rows.map((row) => row.month)

describe('visibleMonths', () => {
  it('starts and ends with the months that have entries', () => {
    expect(shown(visibleMonths(year, { compare: false }))).toEqual([
      '2026-04',
      '2026-05',
      '2026-06',
    ])
  })

  it('counts last year when the comparison is on', () => {
    expect(shown(visibleMonths(year, { compare: true }))[0]).toBe('2026-02')
  })

  it('keeps the chosen month', () => {
    expect(shown(visibleMonths(year, { compare: false, keep: '2026-07' }))).toEqual([
      '2026-04',
      '2026-05',
      '2026-06',
      '2026-07',
    ])
  })

  it('shows every month when none has entries', () => {
    expect(visibleMonths([month('2026-01'), month('2026-02')], { compare: false })).toHaveLength(2)
  })
})
