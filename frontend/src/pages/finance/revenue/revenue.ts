import dayjs from 'dayjs'

import type {
  FinanceRevenueListParams,
  Revenue,
  RevenueSource,
  RevenueSourceTotals,
  RevenueSummary,
} from '../../../api/generated/model'
import { formatDay, formatMonth } from '../../../lib/format'

export function monthParams(month: string, showArchived = false): FinanceRevenueListParams {
  const start = dayjs(`${month}-01`)
  return {
    date_after: start.format('YYYY-MM-DD'),
    date_before: start.endOf('month').format('YYYY-MM-DD'),
    ...(showArchived ? {} : { is_archived: false }),
  }
}

/** New revenue starts today in the current month, and on the first day in other months. */
export function defaultDate(month: string, today: string): string {
  return today.startsWith(`${month}-`) ? today : `${month}-01`
}

export type SourceTotal = { source: RevenueSource; totals: RevenueSourceTotals | undefined }

/** Every active source, even without revenue yet; archived ones only when they have some. */
export function sourceTotals(
  sources: readonly RevenueSource[],
  summary: RevenueSummary | undefined,
): SourceTotal[] {
  const totals = new Map(summary?.sources.map((row) => [row.source_id, row]))
  return sources
    .filter((source) => !source.is_archived || totals.has(source.id))
    .map((source) => ({ source, totals: totals.get(source.id) }))
}

/** Active sources, plus the archived one the revenue already has. */
export function sourceOptions(sources: readonly RevenueSource[], current?: number) {
  return sources
    .filter((source) => !source.is_archived || source.id === current)
    .map((source) => ({ value: String(source.id), label: source.name }))
}

/** "10.11.2026", or "listopad 2026" for a whole month. */
export function revenueDate(revenue: Revenue): string {
  return revenue.is_whole_month ? formatMonth(revenue.date.slice(0, 7)) : formatDay(revenue.date)
}
