import type { Dayjs } from 'dayjs'

import type { MessageKindEnum, MessageStatusEnum } from '../../../api/generated/model'

export const RANGES = ['today', 'two', 'month'] as const
export type Range = (typeof RANGES)[number]

/** The days of the log's range, in the salon's dates (YYYY-MM-DD). */
export function rangeDates(range: Range, today: Dayjs): { date_from: string; date_to: string } {
  const day = (value: Dayjs) => value.format('YYYY-MM-DD')
  if (range === 'month') {
    return { date_from: day(today.startOf('month')), date_to: day(today.endOf('month')) }
  }
  return { date_from: day(today), date_to: day(range === 'two' ? today.add(1, 'day') : today) }
}

export const STATUS_FILTERS = {
  all: [],
  scheduled: ['scheduled', 'sending'],
  went: ['sent', 'delivered'],
  failed: ['failed'],
  skipped: ['skipped'],
  cancelled: ['cancelled'],
} satisfies Record<string, MessageStatusEnum[]>
export type StatusFilter = keyof typeof STATUS_FILTERS

export type RowAction = 'cancel' | 'sendNow' | 'resend'

/** What can be done with a row: a planned one can be stopped or sent now, a failed one again. A
 * code cannot: it is not kept, and the client asks for a new one herself. */
export function rowActions(status: MessageStatusEnum, kind: MessageKindEnum): RowAction[] {
  if (kind === 'phone_code') return []
  if (status === 'scheduled') return ['cancel', 'sendNow']
  if (status === 'failed') return ['resend']
  return []
}

/** "today" and its neighbours read as words in the log; other days as dates. */
export function nearDay(moment: Dayjs, today: Dayjs): 'yesterday' | 'today' | 'tomorrow' | null {
  const days = moment.startOf('day').diff(today.startOf('day'), 'day')
  if (days === -1) return 'yesterday'
  if (days === 0) return 'today'
  if (days === 1) return 'tomorrow'
  return null
}
