import { describe, expect, it } from 'vitest'

import { formatDate, formatDateTime, formatLongDate, formatMoney, formatPersonName } from './format'

const nbsp = ' '

describe('formatMoney', () => {
  it.each([
    ['1234.56', `1${nbsp}234,56${nbsp}zł`],
    [1234567.8, `1${nbsp}234${nbsp}567,80${nbsp}zł`],
    ['0.5', `0,50${nbsp}zł`],
    ['-99.99', `-99,99${nbsp}zł`],
  ])('formats %j as Polish złoty', (amount, expected) => {
    expect(formatMoney(amount)).toBe(expected)
  })
})

describe('dates', () => {
  // 23:30 UTC on 4 December is already 5 December in Warsaw.
  const lateEvening = '2026-12-04T23:30:00Z'

  it('shows dates in the Warsaw time zone', () => {
    expect(formatDate(lateEvening)).toBe('05.12.2026')
    expect(formatDateTime(lateEvening)).toBe('05.12.2026 00:30')
  })

  it('writes long dates in Polish', () => {
    expect(formatLongDate('2026-12-04T12:00:00Z')).toBe('piątek, 4 grudnia 2026')
  })

  it('follows summer time', () => {
    expect(formatDateTime('2026-07-01T12:00:00Z')).toBe('01.07.2026 14:00')
  })
})

describe('formatPersonName', () => {
  it.each([
    [{ first_name: 'Anna', last_name: 'Kowalska', email: 'anna@example.com' }, 'Anna Kowalska'],
    [{ first_name: 'Anna', last_name: '', email: 'anna@example.com' }, 'Anna'],
    [{ first_name: '', last_name: '', email: 'anna@example.com' }, 'anna@example.com'],
  ])('writes %j as %s', (person, expected) => {
    expect(formatPersonName(person)).toBe(expected)
  })
})
