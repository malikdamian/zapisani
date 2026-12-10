import type { DashboardMonth } from '../../../api/generated/model'

function hasEntries(row: DashboardMonth, compare: boolean): boolean {
  const values = [row.revenue, row.expenses]
  if (compare) values.push(row.previous_revenue, row.previous_expenses)
  return values.some((value) => Number(value) !== 0)
}

/** The months from the first to the last one with entries, always including ``keep``. */
export function visibleMonths(
  months: DashboardMonth[],
  { compare, keep }: { compare: boolean; keep?: string },
): DashboardMonth[] {
  const shown = months.flatMap((row, index) =>
    hasEntries(row, compare) || row.month === keep ? [index] : [],
  )
  if (shown.length === 0) return months
  return months.slice(shown[0], shown[shown.length - 1] + 1)
}
