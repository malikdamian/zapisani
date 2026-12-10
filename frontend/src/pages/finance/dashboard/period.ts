import type { Comparison, DashboardSummary } from '../../../api/generated/model'
import { formatDayRange, formatMonthRange } from '../../../lib/format'
import { filtersToSearchParams } from '../expenses/filters'
import { type Period, yearPeriod } from '../period'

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
    period,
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
