import { describe, expect, it } from 'vitest'

import { calendarFile } from './calendarFile'
import { newKey, polishPhone } from './draft'
import { openingHoursText } from './openingHours'
import { startOf } from './times'

describe('polishPhone', () => {
  it.each(['500555123', '500 555 123', '+48 500-555-123', '0048500555123', '48500555123'])(
    'reads %s',
    (typed) => expect(polishPhone(typed)).toBe('+48500555123'),
  )
  it.each(['', '500 555 12', '+49 1512 3456789', '5005551234'])('refuses "%s"', (typed) =>
    expect(polishPhone(typed)).toBeNull(),
  )
})

it('makes a new UUID each time', () => {
  const key = newKey()
  expect(key).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
  expect(newKey()).not.toBe(key)
})

it("reads an hour in the salon's time, also in summer", () => {
  expect(startOf('2027-01-05', '9:15')).toBe('2027-01-05T08:15:00.000Z')
  expect(startOf('2027-07-05', '14:00')).toBe('2027-07-05T12:00:00.000Z')
})

describe('the opening hours', () => {
  const day = (weekday: number, opens: string, closes: string) => ({
    weekday,
    opens_at: `${opens}:00`,
    closes_at: `${closes}:00`,
  })
  it('join neighbouring days with the same hours', () => {
    const hours = [0, 1, 2, 4].map((weekday) => day(weekday, '08:00', '19:00'))
    expect(openingHoursText([...hours, day(5, '09:30', '15:00')])).toBe(
      'pn–śr 8:00–19:00, pt 8:00–19:00, so 9:30–15:00',
    )
    expect(openingHoursText([])).toBe('')
  })
})

describe('the calendar file', () => {
  const event = {
    id: '5-abc',
    start: '2027-01-05T09:15:00Z',
    end: '2027-01-05T10:45:00Z',
    title: 'Manicure – Salon Demo',
    place: 'ul. Przykładowa 1, Warszawa',
    text: 'Telefon: 22 555 01 23',
  }
  const now = new Date('2026-12-26T10:00:00Z')

  it('has the times in UTC and escaped texts', () => {
    const lines = calendarFile(event, now).split('\r\n')
    expect(lines).toContain('DTSTAMP:20261226T100000Z')
    expect(lines).toContain('DTSTART:20270105T091500Z')
    expect(lines).toContain('DTEND:20270105T104500Z')
    expect(lines).toContain('LOCATION:ul. Przykładowa 1\\, Warszawa')
    expect(lines.at(-1)).toBe('')
  })

  it('folds long lines without cutting a letter', () => {
    const title = 'Zażółć gęślą jaźń; '.repeat(8)
    const file = calendarFile({ ...event, title }, now)
    const lines = file.split('\r\n')
    expect(lines.every((line) => new TextEncoder().encode(line).length <= 75)).toBe(true)
    expect(file.replaceAll('\r\n ', '')).toContain('Zażółć gęślą jaźń\\; '.repeat(8))
  })
})
