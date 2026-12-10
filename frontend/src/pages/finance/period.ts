import { currentMonth, isMonth } from './month'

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

/** How a tab shows the module's period: any kind of period, or one month of it. */
export type PeriodMode = 'any' | 'month'

/** The current month while the period lasts, otherwise its last month. */
export function monthIn(period: Period, now?: Date): string {
  const month = currentMonth(now)
  return period.start <= month && month <= period.end ? month : period.end
}

export function tabPeriod(period: Period, mode: PeriodMode, now?: Date): Period {
  return mode === 'month' && period.kind !== 'month' ? monthPeriod(monthIn(period, now)) : period
}

const PERIOD_KEYS = ['month', 'period', 'year', 'start', 'end']

export function hasPeriod(params: URLSearchParams): boolean {
  return PERIOD_KEYS.some((key) => params.has(key))
}

/** The address with another period; the tab's other filters stay. */
export function withPeriod(params: URLSearchParams, period: Period): URLSearchParams {
  const next = new URLSearchParams(params)
  PERIOD_KEYS.forEach((key) => next.delete(key))
  periodToSearchParams(period).forEach((value, key) => next.set(key, value))
  return next
}

/** The period to carry to another tab ("?month=2026-11"), or nothing when none was chosen. */
export function periodSearch(params: URLSearchParams, mode: PeriodMode, now?: Date): string {
  if (!hasPeriod(params)) return ''
  return `?${periodToSearchParams(tabPeriod(parsePeriod(params, now), mode, now)).toString()}`
}
