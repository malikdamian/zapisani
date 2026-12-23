import { describe, expect, it } from 'vitest'

import type { Me, StaffMember, TimeOff } from '../../../api/generated/model'
import { monthDays } from '../schedule/schedule'
import { canCancel, dayCount, daysOffByCell, requestablePeople, startPerson } from './timeOff'

function row(
  person: number,
  first: string,
  last: string,
  status: TimeOff['status'] = 'approved',
): TimeOff {
  return {
    id: 1,
    staff_member: person,
    first_day: first,
    last_day: last,
    kind: 'vacation',
    status,
    note: '',
    requested_by: null,
    decided_by: null,
    decided_at: null,
    created_at: '2027-01-01T10:00:00Z',
  }
}

const me = (permissions: Me['permissions'], staff_member: number | null) =>
  ({ permissions, staff_member }) as Me
const person = (id: number, is_active = true) => ({ id, is_active }) as StaffMember

describe('dayCount', () => {
  it('counts both the first and the last day', () => {
    expect(dayCount('2027-02-03', '2027-02-03')).toBe(1)
    expect(dayCount('2027-02-27', '2027-03-02')).toBe(4)
  })
})

describe('daysOffByCell', () => {
  it('marks the days inside the month, with the kind when it is known', () => {
    const off = daysOffByCell(
      [
        { staff_member: 1, first_day: '2027-01-30', last_day: '2027-02-02', kind: 'sick_leave' },
        { staff_member: 2, first_day: '2027-02-27', last_day: '2027-03-03', kind: null },
      ],
      monthDays('2027-02'),
    )
    expect([...off.keys()]).toEqual([
      '1:2027-02-01',
      '1:2027-02-02',
      '2:2027-02-27',
      '2:2027-02-28',
    ])
    expect(off.get('1:2027-02-01')).toBe('sick_leave')
    expect(off.get('2:2027-02-27')).toBeNull()
  })
})

describe('requestablePeople', () => {
  const people = [person(1), person(2), person(3, false)]

  it('offers planners every active person and others only themselves', () => {
    expect(requestablePeople(me(['edit_all_schedules'], null), people).map((p) => p.id)).toEqual([
      1, 2,
    ])
    expect(requestablePeople(me(['edit_own_schedule'], 2), people).map((p) => p.id)).toEqual([2])
    expect(requestablePeople(me(['edit_own_schedule'], null), people)).toEqual([])
    expect(requestablePeople(me(['view_all_schedules'], 2), people)).toEqual([])
  })
})

describe('startPerson', () => {
  it('is the person chosen in Grafik, or the only one', () => {
    expect(startPerson([person(1), person(2)], 2)).toBe(2)
    expect(startPerson([person(1), person(2)], undefined)).toBeUndefined()
    expect(startPerson([person(1), person(2)], 9)).toBeUndefined()
    expect(startPerson([person(1)], 9)).toBe(1)
  })
})

describe('canCancel', () => {
  const today = '2027-02-10'

  it('lets a person cancel her own time off until it starts', () => {
    const own = me(['edit_own_schedule'], 1)
    expect(canCancel(own, row(1, '2027-02-01', '2027-02-02', 'requested'), today)).toBe(true)
    expect(canCancel(own, row(1, '2027-02-11', '2027-02-12'), today)).toBe(true)
    expect(canCancel(own, row(1, '2027-02-10', '2027-02-12'), today)).toBe(false)
    expect(canCancel(own, row(2, '2027-02-11', '2027-02-12'), today)).toBe(false)
    expect(canCancel(own, row(1, '2027-02-11', '2027-02-12', 'rejected'), today)).toBe(false)
    expect(
      canCancel(me(['view_all_schedules'], 1), row(1, '2027-02-11', '2027-02-12'), today),
    ).toBe(false)
  })

  it('lets planners cancel anyone’s active time off', () => {
    const planner = me(['edit_all_schedules'], null)
    expect(canCancel(planner, row(2, '2027-02-01', '2027-02-12'), today)).toBe(true)
    expect(canCancel(planner, row(2, '2027-02-01', '2027-02-12', 'cancelled'), today)).toBe(false)
  })
})
