import dayjs from 'dayjs'

import type { ReportPeriodEnum, ServiceRow } from '../../api/generated/model'

/** Raporty (REP-1): periods, revenue bars and services folded into their categories. */

/** The first day of the period ``steps`` months or years from ``date``. */
export function shiftPeriod(date: string, period: ReportPeriodEnum, steps: number): string {
  const unit = period === 'year' ? 'year' : 'month'
  return dayjs(date).add(steps, unit).startOf(unit).format('YYYY-MM-DD')
}

/** How long a revenue bar is, in percent of the largest value. */
export function share(value: string, values: readonly string[]): number {
  const largest = Math.max(0, ...values.map(Number))
  return largest > 0 ? Math.round((Number(value) / largest) * 100) : 0
}

export type ServiceLine =
  { kind: 'service'; row: ServiceRow; first: boolean } | { kind: 'category'; row: ServiceRow }

/** The services in category order; a folded category shows as one line with its sums. */
export function serviceLines(
  rows: readonly ServiceRow[],
  categories: readonly ServiceRow[],
  folded: ReadonlySet<number | null>,
): ServiceLine[] {
  return categories.flatMap((category): ServiceLine[] => {
    if (folded.has(category.category)) return [{ kind: 'category', row: category }]
    return rows
      .filter((row) => row.category === category.category)
      .map((row, index) => ({ kind: 'service', row, first: index === 0 }))
  })
}
