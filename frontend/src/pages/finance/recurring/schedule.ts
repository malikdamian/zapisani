import dayjs from 'dayjs'

import type {
  FrequencyEnum,
  RecurringExpense,
  RecurringExpenseOccurrence,
} from '../../../api/generated/model'
import { APP_TIME_ZONE } from '../../../lib/format'
import { fromCents, toCents } from '../../../lib/money'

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

const MONTHS_BETWEEN: Record<FrequencyEnum, number> = { monthly: 1, quarterly: 3, yearly: 12 }

/** Payments due in months before the current one, for a new recurring expense to ask about. */
export function pastPayments(
  recurring: {
    frequency: FrequencyEnum
    first_due_date: string
    end_date?: string | null
  },
  day = today(),
): number {
  const monthStart = `${day.slice(0, 7)}-01`
  const first = dayjs(recurring.first_due_date)
  if (!first.isValid()) return 0
  const step = MONTHS_BETWEEN[recurring.frequency]
  let count = 0
  // dayjs moves the 31st to the last day of shorter months, as the backend does.
  for (;;) {
    const due = first.add(count * step, 'month').format('YYYY-MM-DD')
    if (due >= monthStart || (recurring.end_date && due > recurring.end_date)) return count
    count += 1
  }
}

/** 0 on the due date, then the days it is late. */
export function daysOverdue(dueDate: string, day = today()): number {
  return dayjs(day).diff(dayjs(dueDate), 'day')
}

export function entriesTotal(entries: readonly RecurringExpenseOccurrence[]): string {
  return fromCents(
    entries.reduce((sum, entry) => sum + toCents(entry.recurring_expense.gross_amount), 0),
  )
}

export type MonthEntries = {
  /** "2026-11" */
  month: string
  entries: RecurringExpenseOccurrence[]
  total: string
}

export function entriesByMonth(entries: readonly RecurringExpenseOccurrence[]): MonthEntries[] {
  const months = new Map<string, RecurringExpenseOccurrence[]>()
  for (const entry of entries) {
    const month = entry.due_date.slice(0, 7)
    months.set(month, [...(months.get(month) ?? []), entry])
  }
  return [...months]
    .sort(([first], [second]) => first.localeCompare(second))
    .map(([month, items]) => ({ month, entries: items, total: entriesTotal(items) }))
}
