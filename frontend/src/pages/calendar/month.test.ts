import { describe, expect, it } from 'vitest'

import type { MonthDay, StaffMember } from '../../api/generated/model'
import { monthLines, monthTag } from './month'

const anna = { id: 1, first_name: 'Anna', position: 0 } as StaffMember
const celina = { id: 2, first_name: 'Celina', position: 1 } as StaffMember
const dorota = { id: 3, first_name: 'Dorota', position: 2 } as StaffMember

const day: MonthDay = {
  date: '2026-12-21',
  opens_at: '08:00:00',
  closes_at: '19:00:00',
  closed_day: null,
  blocks: [],
  people: [
    {
      staff_member: 2,
      hours: [],
      absent: true,
      absence_kind: 'vacation',
      visits: 0,
      free_minutes: 0,
    },
    {
      staff_member: 1,
      hours: [
        { start: '08:00:00', end: '12:00:00' },
        { start: '13:00:00', end: '16:30:00' },
      ],
      absent: false,
      absence_kind: null,
      visits: 5,
      free_minutes: 90,
    },
    // Someone who no longer takes bookings is not in the list of people.
    { staff_member: 9, hours: [], absent: false, absence_kind: null, visits: 1, free_minutes: 0 },
  ],
}

describe('monthLines', () => {
  it('lists everyone working or away in the order of the people', () => {
    expect(monthLines(day, [anna, celina, dorota], null)).toEqual([
      { kind: 'visits', person: anna, visits: 5 },
      { kind: 'absent', person: celina, absence: 'vacation' },
    ])
  })

  it('shows one person her hours, visits and free time', () => {
    expect(monthLines(day, [anna, celina, dorota], 1)).toEqual([
      { kind: 'hours', person: anna, hours: '8–12, 13–16:30' },
      { kind: 'summary', visits: 5, free: 90 },
    ])
    expect(monthLines(day, [anna, celina, dorota], 2)).toEqual([
      { kind: 'absent', person: celina, absence: 'vacation' },
    ])
    expect(monthLines(day, [anna, celina, dorota], 3)).toEqual([])
  })
})

describe('monthTag', () => {
  it('names a closed day and marks days the salon does not open', () => {
    expect(monthTag(day)).toEqual({ name: null, closed: false })
    expect(monthTag({ ...day, opens_at: null, closes_at: null })).toEqual({
      name: null,
      closed: true,
    })
    expect(monthTag({ ...day, opens_at: null, closed_day: 'Wigilia' })).toEqual({
      name: 'Wigilia',
      closed: true,
    })
  })
})
