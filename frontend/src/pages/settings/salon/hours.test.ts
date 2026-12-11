import { describe, expect, it } from 'vitest'

import type { ClosedDay, OpeningHours } from '../../../api/generated/model'
import { closedDaysOf, dayChanges, dayError, type DayForm, toDayForms } from './hours'

function row(id: number, weekday: OpeningHours['weekday'], is_closed = false): OpeningHours {
  return { id, weekday, opens_at: '08:00:00', closes_at: '19:00:00', is_closed }
}

function form(overrides: Partial<DayForm> = {}): DayForm {
  return { id: 1, weekday: 0, open: true, opensAt: '08:00', closesAt: '19:00', ...overrides }
}

describe('toDayForms', () => {
  it('starts on Monday and shortens the times', () => {
    expect(toDayForms([row(7, 6, true), row(1, 0)])).toEqual([
      { id: 1, weekday: 0, open: true, opensAt: '08:00', closesAt: '19:00' },
      { id: 7, weekday: 6, open: false, opensAt: '08:00', closesAt: '19:00' },
    ])
  })
})

describe('dayError', () => {
  it.each([
    [form(), undefined],
    [form({ open: false, opensAt: '' }), undefined],
    [form({ opensAt: '' }), 'hoursRequired'],
    [form({ opensAt: '19:00' }), 'closeAfterOpen'],
    [form({ opensAt: '09:30', closesAt: '09:00' }), 'closeAfterOpen'],
  ])('%o → %s', (day, error) => {
    expect(dayError(day)).toBe(error)
  })
})

describe('dayChanges', () => {
  it('sends only the changed days', () => {
    const saved = [form(), form({ id: 2, weekday: 1 })]
    const edited = [form(), form({ id: 2, weekday: 1, open: false })]

    expect(dayChanges(saved, edited)).toEqual([
      { id: 2, data: { is_closed: true, opens_at: '08:00', closes_at: '19:00' } },
    ])
  })
})

describe('closedDaysOf', () => {
  const day = (id: number, date: string, is_archived = false): ClosedDay => ({
    id,
    date,
    name: '',
    is_archived,
  })
  const days = [
    day(1, '2027-05-01'),
    day(2, '2027-01-01'),
    day(3, '2026-12-25'),
    day(4, '2027-01-06', true),
  ]

  it('shows the days of a year by date', () => {
    expect(closedDaysOf(days, 2027, false).map((item) => item.id)).toEqual([2, 1])
  })

  it('shows archived days when asked', () => {
    expect(closedDaysOf(days, 2027, true).map((item) => item.id)).toEqual([2, 4, 1])
  })
})
