import { describe, expect, it } from 'vitest'

import {
  bookingDay,
  canGetSms,
  dueApiParams,
  dueSearchParams,
  dueWhen,
  parseDueFilters,
} from './due'

const TODAY = '2026-12-23'

describe('dueWhen', () => {
  it.each([
    ['2026-12-23', { key: 'today' }],
    ['2026-12-24', { key: 'tomorrow' }],
    ['2026-12-30', { key: 'inDays', count: 7 }],
    ['2026-12-22', { key: 'daysLate', count: 1 }],
    ['2026-12-17', { key: 'daysLate', count: 6 }],
    ['2026-12-16', { key: 'weeksLate', count: 1 }],
    ['2026-12-01', { key: 'weeksLate', count: 3 }],
  ])('%s', (day, expected) => {
    expect(dueWhen(day, TODAY)).toEqual(expected)
  })
})

it('books on her date, or today when it has passed', () => {
  expect(bookingDay({ day: '2026-12-30' }, TODAY)).toBe('2026-12-30')
  expect(bookingDay({ day: '2026-12-01' }, TODAY)).toBe(TODAY)
})

it.each([
  ['available', true],
  ['planned', true],
  ['recent_campaign', true],
  ['scheduled', false],
  ['sent', false],
  ['no_consent', false],
  ['no_phone', false],
] as const)('offers the SMS in the state %s: %s', (state, offered) => {
  expect(canGetSms(state)).toBe(offered)
})

it('keeps the filters in the address and drops wrong ones', () => {
  const filters = { state: 'overdue', person: 4, page: 2 } as const

  expect(parseDueFilters(dueSearchParams(filters))).toEqual(filters)
  expect(dueSearchParams({ state: 'all', person: null, page: 1 }).toString()).toBe('')
  expect(parseDueFilters(new URLSearchParams('state=x&person=-1&page=a'))).toEqual({
    state: 'all',
    person: null,
    page: 1,
  })
  expect(dueApiParams(filters)).toEqual({ state: 'overdue', staff_member: 4, page: 2 })
})
