import { describe, expect, it } from 'vitest'

import type { RecurringExpenseOccurrence } from '../../../api/generated/model'
import { daysOverdue, entriesByMonth, pastPayments, schedule } from './schedule'

describe('schedule', () => {
  it('takes the payment day and date from the first payment', () => {
    expect(schedule({ frequency: 'yearly', first_due_date: '2027-03-10', end_date: null })).toEqual(
      { frequency: 'yearly', day: 10, date: '10 marca', until: null },
    )
    expect(
      schedule({ frequency: 'monthly', first_due_date: '2026-01-31', end_date: '2027-06-30' }),
    ).toMatchObject({ day: 31, until: '2027-06-30' })
  })
})

describe('pastPayments', () => {
  const today = '2026-12-10'

  it('counts the payments of the months before the current one', () => {
    expect(pastPayments({ frequency: 'monthly', first_due_date: '2026-08-31' }, today)).toBe(4)
    expect(pastPayments({ frequency: 'quarterly', first_due_date: '2026-05-15' }, today)).toBe(3)
    expect(pastPayments({ frequency: 'yearly', first_due_date: '2025-12-20' }, today)).toBe(1)
  })

  it('stops at the end date and ignores the current month', () => {
    expect(
      pastPayments(
        { frequency: 'monthly', first_due_date: '2026-08-10', end_date: '2026-09-30' },
        today,
      ),
    ).toBe(2)
    expect(pastPayments({ frequency: 'monthly', first_due_date: '2026-12-01' }, today)).toBe(0)
    expect(pastPayments({ frequency: 'monthly', first_due_date: '' }, today)).toBe(0)
  })
})

describe('daysOverdue', () => {
  it('counts the days after the due date', () => {
    expect(daysOverdue('2026-12-10', '2026-12-10')).toBe(0)
    expect(daysOverdue('2026-11-10', '2026-12-10')).toBe(30)
  })
})

describe('entriesByMonth', () => {
  const entry = (id: number, dueDate: string, amount: string): RecurringExpenseOccurrence => ({
    id,
    due_date: dueDate,
    status: 'pending',
    expense: null,
    recurring_expense: {
      id,
      name: `Koszt ${id}`,
      category: 1,
      gross_amount: amount,
      vat_rate: '',
      supplier: '',
      payment_method: 'transfer',
      is_archived: false,
    },
  })

  it('groups entries by month with their total', () => {
    const groups = entriesByMonth([
      entry(1, '2026-11-10', '3000.00'),
      entry(2, '2026-12-05', '120.50'),
      entry(3, '2026-11-15', '99.99'),
    ])

    expect(
      groups.map(({ month, entries, total }) => [month, entries.map((e) => e.id), total]),
    ).toEqual([
      ['2026-11', [1, 3], '3099.99'],
      ['2026-12', [2], '120.50'],
    ])
  })
})
