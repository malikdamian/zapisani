import dayjs from 'dayjs'

import type { FrequencyEnum, RecurringExpense } from '../../../api/generated/model'
import { APP_TIME_ZONE } from '../../../lib/format'

export type Schedule = {
  frequency: FrequencyEnum
  /** The payment day of the month. */
  day: number
  /** "10 marca", for yearly payments. */
  date: string
  /** The end date, if there is one. */
  until: string | null
}

export function schedule(
  recurring: Pick<RecurringExpense, 'frequency' | 'first_due_date' | 'end_date'>,
): Schedule {
  const first = dayjs(recurring.first_due_date)
  return {
    frequency: recurring.frequency,
    day: first.date(),
    date: first.format('D MMMM'),
    until: recurring.end_date ?? null,
  }
}

export function today(): string {
  return dayjs().tz(APP_TIME_ZONE).format('YYYY-MM-DD')
}
