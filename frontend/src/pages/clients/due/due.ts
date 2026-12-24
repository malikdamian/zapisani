import dayjs from 'dayjs'

import type {
  DueClient,
  ReturnSmsStateEnum,
  ReturnsListParams,
  ReturnsListState,
} from '../../../api/generated/model'

export const DUE_STATES = ['all', 'week', 'overdue'] as const satisfies ReturnsListState[]

export type DueFilters = { state: ReturnsListState; person: number | null; page: number }

function positive(value: string | null): number | null {
  const number = Number(value)
  return Number.isInteger(number) && number > 0 ? number : null
}

export function parseDueFilters(params: URLSearchParams): DueFilters {
  const state = DUE_STATES.find((value) => value === params.get('state')) ?? 'all'
  return { state, person: positive(params.get('person')), page: positive(params.get('page')) ?? 1 }
}

export function dueSearchParams({ state, person, page }: DueFilters): URLSearchParams {
  const params = new URLSearchParams()
  if (state !== 'all') params.set('state', state)
  if (person !== null) params.set('person', String(person))
  if (page > 1) params.set('page', String(page))
  return params
}

export function dueApiParams({ state, person, page }: DueFilters): ReturnsListParams {
  return { state, staff_member: person ?? undefined, page }
}

export type DueWhen =
  { key: 'today' | 'tomorrow' } | { key: 'inDays' | 'daysLate' | 'weeksLate'; count: number }

/** How far the return date is, in days or, once a week has passed, in whole weeks. */
export function dueWhen(day: string, today: string): DueWhen {
  const days = dayjs(day).diff(today, 'day')
  if (days === 0) return { key: 'today' }
  if (days === 1) return { key: 'tomorrow' }
  if (days > 0) return { key: 'inDays', count: days }
  if (days > -7) return { key: 'daysLate', count: -days }
  return { key: 'weeksLate', count: Math.floor(-days / 7) }
}

/** Whether "Wyślij SMS" is offered: she agreed to promotions and has not got this SMS yet. */
export function canGetSms(state: ReturnSmsStateEnum): boolean {
  return ['available', 'planned', 'recent_campaign'].includes(state)
}

/** The day "Umów" opens: her date, or today when it has passed. */
export function bookingDay({ day }: Pick<DueClient, 'day'>, today: string): string {
  return day < today ? today : day
}
