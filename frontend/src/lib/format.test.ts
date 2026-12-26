import { describe, expect, it } from 'vitest'

import {
  formatDate,
  formatDateTime,
  formatDay,
  formatDayMonth,
  formatDayHeading,
  formatDayTitle,
  formatDayOfMonth,
  formatDayRange,
  formatDuration,
  formatFileSize,
  formatLongDate,
  formatLongDay,
  formatMoney,
  formatClockRange,
  formatMonth,
  formatMonthTitle,
  formatMonthRange,
  formatPercent,
  formatShortWeek,
  formatLongDuration,
  formatWeek,
  formatWeekdayDay,
  formatPersonName,
  formatPhone,
  formatPrice,
  formatRate,
  formatHour,
  formatTime,
  formatTimeRange,
  formatShortDay,
  formatWeekday,
  formatWeekdayInText,
  formatWeekdayShort,
} from './format'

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

  it('shows the sign of a difference', () => {
    expect(formatMoney('5', { signed: true })).toBe(`+5,00${nbsp}zł`)
    expect(formatMoney(-5, { signed: true })).toBe(`-5,00${nbsp}zł`)
    expect(formatMoney('0.00', { signed: true })).toBe(`0,00${nbsp}zł`)
  })
})

describe('dates', () => {
  // 23:30 UTC on 4 December is already 5 December in Warsaw.
  const lateEvening = '2026-12-04T23:30:00Z'

  it('shows a day of a list within a year', () => {
    expect(formatDayMonth('2026-12-04')).toBe('4.12')
  })

  it('writes a day as a title with only the weekday capitalised', () => {
    expect(formatDayTitle('2026-12-12')).toBe('Sobota, 12 grudnia 2026')
    expect(formatDayHeading('2026-12-12', '2026-12-22')).toBe('Sobota, 12 grudnia')
    expect(formatDayHeading('2027-01-01', '2026-12-22')).toBe('Piątek, 1 stycznia 2027')
    expect(formatDayHeading('2026-12-12', '2026-12-22', { short: true })).toBe('So, 12 grudnia')
  })

  it('names a week and its days without a year', () => {
    expect(formatWeek('2027-01-04', '2027-01-10')).toBe('4–10 stycznia')
    expect(formatWeek('2026-12-28', '2027-01-03')).toBe('28 grudnia – 3 stycznia')
    expect(formatWeekdayDay('2027-01-13')).toBe('śr 13.01')
  })

  it('writes a length for clients in words', () => {
    expect(formatLongDuration(45)).toBe(`45${nbsp}min`)
    expect(formatLongDuration(90)).toBe(`1${nbsp}godz. 30${nbsp}min`)
  })

  it('shortens a week', () => {
    expect(formatShortWeek('2026-12-21', '2026-12-27')).toBe('21–27.12')
    expect(formatShortWeek('2026-12-28', '2027-01-03')).toBe('28.12–3.01')
  })

  it('shows dates in the Warsaw time zone', () => {
    expect(formatDate(lateEvening)).toBe('05.12.2026')
    expect(formatDateTime(lateEvening)).toBe('05.12.2026 00:30')
    expect(formatTime(lateEvening)).toBe('00:30')
    expect(formatHour(lateEvening)).toBe('0:30')
    expect(formatTimeRange('2026-12-04T08:00:00Z', '2026-12-04T09:30:00Z')).toBe('9:00–10:30')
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

describe('formatFileSize', () => {
  it('uses KB below a megabyte and MB above', () => {
    expect(formatFileSize(300)).toBe('1 KB')
    expect(formatFileSize(250 * 1024)).toBe('250 KB')
    expect(formatFileSize(1.25 * 1024 * 1024)).toBe('1,3 MB')
  })
})

describe('formatMonth', () => {
  it('names the month in Polish', () => {
    expect(formatMonth('2026-12')).toBe('grudzień 2026')
    expect(formatMonth('2027-01')).toBe('styczeń 2027')
  })
})

describe('formatMonthTitle', () => {
  it('names the month of a day with a capital letter', () => {
    expect(formatMonthTitle('2026-12-16')).toBe('Grudzień 2026')
  })
})

describe('formatClockRange', () => {
  it('drops the minutes of whole hours', () => {
    expect(formatClockRange('08:00:00', '16:00:00')).toBe('8–16')
    expect(formatClockRange('08:30:00', '16:45:00')).toBe('8:30–16:45')
  })
})

describe('formatDay', () => {
  it('shows a date without moving it to another time zone', () => {
    expect(formatDay('2026-11-30')).toBe('30.11.2026')
  })
})

describe('formatLongDay', () => {
  it('names the weekday of a date without a time', () => {
    expect(formatLongDay('2027-01-01')).toBe('piątek, 1 stycznia 2027')
  })
})

describe('formatWeekday', () => {
  it('counts the weekdays from Monday', () => {
    expect([0, 4, 6].map(formatWeekday)).toEqual(['poniedziałek', 'piątek', 'niedziela'])
  })
})

describe('formatWeekdayShort and formatShortDay', () => {
  it('uses the short Polish weekday names', () => {
    expect([0, 6].map(formatWeekdayShort)).toEqual(['Pn', 'Nd'])
    expect(formatShortDay('2027-02-03')).toBe('Śr 3')
  })
})

describe('formatMonthRange', () => {
  it('names the year once within a year', () => {
    expect(formatMonthRange('2026-01', '2026-12')).toBe('styczeń – grudzień 2026')
  })

  it('names both years across years', () => {
    expect(formatMonthRange('2025-11', '2026-02')).toBe('listopad 2025 – luty 2026')
  })

  it('is one month when both are the same', () => {
    expect(formatMonthRange('2026-11', '2026-11')).toBe('listopad 2026')
  })
})

describe('formatPercent', () => {
  it('shows one decimal place at most', () => {
    expect(formatPercent('53.3')).toBe('53,3%')
    expect(formatPercent(12)).toBe('12%')
  })

  it('shows the sign of a change', () => {
    expect(formatPercent(12.46, { signed: true })).toBe('+12,5%')
    expect(formatPercent(-4, { signed: true })).toBe('-4%')
    expect(formatPercent(0, { signed: true })).toBe('0%')
  })
})

describe('formatDayOfMonth', () => {
  it('names the month in the genitive', () => {
    expect(formatDayOfMonth('2026-12-10')).toBe('10 grudnia')
  })
})

describe('formatDayRange', () => {
  it('writes days of one month once', () => {
    expect(formatDayRange('2026-11-01', '2026-11-10')).toBe('1–10 listopada 2026')
    expect(formatDayRange('2026-11-01', '2026-11-01')).toBe('1 listopada 2026')
  })

  it('writes the year once within a year, and twice across years', () => {
    expect(formatDayRange('2025-01-01', '2025-11-15')).toBe('1 stycznia – 15 listopada 2025')
    expect(formatDayRange('2025-12-01', '2026-01-10')).toBe('1 grudnia 2025 – 10 stycznia 2026')
  })
})

describe('formatPrice', () => {
  it.each([
    ['120.00', null, `120${nbsp}zł`],
    ['99.50', undefined, `99,50${nbsp}zł`],
    ['1500.00', null, `1${nbsp}500${nbsp}zł`],
    ['150.00', '250.00', `150–250${nbsp}zł`],
    ['150.50', '250.00', `150,50–250${nbsp}zł`],
  ])('formats %j to %j as %j', (price, priceMax, expected) => {
    expect(formatPrice(price, priceMax)).toBe(expected)
  })
})

describe('formatDuration', () => {
  it.each([
    [45, `45${nbsp}min`],
    [60, `1${nbsp}h`],
    [90, `1${nbsp}h 30${nbsp}min`],
    [125, `2${nbsp}h 5${nbsp}min`],
  ])('formats %i minutes as %j', (minutes, expected) => {
    expect(formatDuration(minutes)).toBe(expected)
  })
})

describe('formatRate', () => {
  it('shows a commission rate with two decimal places at most', () => {
    expect(formatRate('38.25')).toBe('38,25%')
    expect(formatRate('30.00')).toBe('30%')
  })
})

describe('formatPhone', () => {
  it('groups Polish numbers in threes', () => {
    expect(formatPhone('+48601234567')).toBe('+48 601 234 567')
  })

  it('keeps other numbers as stored', () => {
    expect(formatPhone('+4915123456789')).toBe('+4915123456789')
    expect(formatPhone('')).toBe('')
  })
})

it('writes a day with its weekday inside a sentence', () => {
  expect(formatWeekdayInText('2027-01-13')).toBe('śr, 13 stycznia')
})
