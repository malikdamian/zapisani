import { describe, expect, it } from 'vitest'

import { firstFreeDay, mondayOf, partsOfDay, weekDays } from './times'

describe('the week', () => {
  it('starts on Monday', () => {
    expect(mondayOf('2027-01-04')).toBe('2027-01-04')
    expect(mondayOf('2027-01-10')).toBe('2027-01-04')
    expect(mondayOf('2027-01-01')).toBe('2026-12-28')
  })

  it('has seven days also when the API gives fewer', () => {
    const days = weekDays('2026-12-28', [{ date: '2026-12-30', times: ['2026-12-30T09:00:00Z'] }])
    expect(days.map(({ date }) => date.slice(-2))).toEqual([
      '28',
      '29',
      '30',
      '31',
      '01',
      '02',
      '03',
    ])
    expect(days.filter(({ times }) => times.length).map(({ date }) => date)).toEqual(['2026-12-30'])
  })
})

describe('the first free day', () => {
  const people = [
    { id: 7, first_day: '2027-01-05' },
    { id: 8, first_day: '2027-01-04' },
    { id: 9, first_day: null },
  ]

  it('is of the chosen person or the nearest of all', () => {
    expect(firstFreeDay(people, 7)).toBe('2027-01-05')
    expect(firstFreeDay(people, 9)).toBeNull()
    expect(firstFreeDay(people, null)).toBe('2027-01-04')
  })
})

describe('the hours of a day', () => {
  it('are in the time of the salon, in groups without empty ones', () => {
    expect(
      partsOfDay(['2027-01-05T07:00:00Z', '2027-01-05T10:45:00Z', '2027-01-05T16:00:00Z']),
    ).toEqual([
      { part: 'morning', hours: ['8:00', '11:45'] },
      { part: 'evening', hours: ['17:00'] },
    ])
  })
})
