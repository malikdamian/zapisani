import type { Comparison, DashboardSummary } from '../../../api/generated/model'
import { formatDayRange, formatMonthRange } from '../../../lib/format'
import { filtersToSearchParams } from '../expenses/filters'
import { currentMonth, isMonth } from '../month'

export type PeriodKind = 'month' | 'year' | 'range'

/** Whole months as "YYYY-MM"; one month has the same start and end. */
export type Period = { kind: PeriodKind; start: string; end: string }

// As on the backend: longer ranges are refused.
export const MAX_MONTHS = 36

const YEAR = /^\d{4}$/

export function monthCount(start: string, end: string): number {
  const [startYear, startMonth] = start.split('-').map(Number)
  const [endYear, endMonth] = end.split('-').map(Number)
  return (endYear - startYear) * 12 + endMonth - startMonth + 1
}

export function monthPeriod(month: string): Period {
  return { kind: 'month', start: month, end: month }
}

export function yearPeriod(year: string): Period {
  return { kind: 'year', start: `${year}-01`, end: `${year}-12` }
}

/** The period from the page address; the current month by default. */
export function parsePeriod(params: URLSearchParams, now?: Date): Period {
  const kind = params.get('period')
  if (kind === 'year') {
    const year = params.get('year') ?? ''
    return yearPeriod(YEAR.test(year) ? year : currentMonth(now).slice(0, 4))
  }
  const month = params.get('month') ?? ''
  if (kind === 'range') {
    const start = params.get('start') ?? ''
    const end = params.get('end') ?? ''
    const count = isMonth(start) && isMonth(end) ? monthCount(start, end) : 0
    if (count >= 1 && count <= MAX_MONTHS) return { kind: 'range', start, end }
  }
  return monthPeriod(isMonth(month) ? month : currentMonth(now))
}

export function periodToSearchParams(period: Period): URLSearchParams {
  switch (period.kind) {
    case 'year':
      return new URLSearchParams({ period: 'year', year: period.start.slice(0, 4) })
    case 'range':
      return new URLSearchParams({ period: 'range', start: period.start, end: period.end })
    default:
      return new URLSearchParams({ month: period.start })
  }
}

/** Switching the kind keeps the last month of the period in view. */
export function changeKind(period: Period, kind: PeriodKind): Period {
  if (kind === 'month') return monthPeriod(period.end)
  if (kind === 'year') return yearPeriod(period.end.slice(0, 4))
  return { kind, start: `${period.end.slice(0, 4)}-01`, end: period.end }
}

/** The chart shows the whole year of a month or a year, and the months of a range. */
export function chartPeriod(period: Period): Period {
  return period.kind === 'range' ? period : yearPeriod(period.end.slice(0, 4))
}

/** The year of the yearly summary: the period's, or the last month's for a range. */
export function exportYear(period: Period): number {
  return Number(period.end.slice(0, 4))
}

/** The Koszty page with the period and a group ("g:<id>") or a category ("c:<id>"). */
export function expensesLink(period: Period, category: string): string {
  const params = filtersToSearchParams({
    month: period.start,
    until: period.end === period.start ? null : period.end,
    category,
    paymentMethod: null,
    search: '',
    showArchived: false,
  })
  return `/finance/expenses?${params.toString()}`
}

/** The change since a year earlier, in %; none when there was nothing to compare with. */
export function changePercent(current: string, previous: string): number | null {
  const before = Number(previous)
  if (!before) return null
  return ((Number(current) - before) / Math.abs(before)) * 100
}

/** Every counted day is in the month in progress, so whole-month costs outweigh the revenue. */
export function isMonthInProgress(summary: DashboardSummary): boolean {
  return summary.until !== null && summary.start === summary.until.slice(0, 7)
}

/** "październik 2026", or "1–10 listopada 2026" for a period in progress. */
export function comparisonLabel({ start, end, until }: Comparison): string {
  return until ? formatDayRange(`${start}-01`, until) : formatMonthRange(start, end)
}

export function hasComparison(previous: DashboardSummary['previous']): boolean {
  return Number(previous.revenue) !== 0 || Number(previous.expenses) !== 0
}
