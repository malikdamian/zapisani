import { describe, expect, it } from 'vitest'

import type { Me, OpeningHours, StaffMember, WorkShift } from '../../../api/generated/model'
import {
  addMonths,
  areaCells,
  byCell,
  canEdit,
  cellErrors,
  changeCells,
  chosenPerson,
  hourLabel,
  minutesByPerson,
  monthDays,
  monthOpening,
  personSearch,
  peopleByDay,
  presets,
  scheduledPeople,
  shiftLabel,
  weeksOfMonth,
  withCells,
} from './schedule'

let nextId = 1
function shift(person: number, date: string, start: string, end: string): WorkShift {
  return {
    id: nextId++,
    staff_member: person,
    date,
    start_time: `${start}:00`,
    end_time: `${end}:00`,
  }
}

describe('monthDays', () => {
  it('lists the days with Monday as weekday 0', () => {
    const days = monthDays('2027-02')
    expect(days).toHaveLength(28)
    expect(days[0]).toEqual({ date: '2027-02-01', day: 1, weekday: 0 })
    expect(days[6].weekday).toBe(6)
  })
})

describe('addMonths', () => {
  it('moves across years', () => {
    expect(addMonths('2027-01', -1)).toBe('2026-12')
    expect(addMonths('2026-12', 1)).toBe('2027-01')
  })
})

describe('shiftLabel', () => {
  it('drops zero minutes', () => {
    expect(shiftLabel('08:00:00', '16:30:00')).toBe('8–16:30')
    expect([hourLabel('09:00:00'), hourLabel('09:30:00')]).toEqual(['9', '9:30'])
  })
})

describe('totals', () => {
  const shifts = [
    shift(1, '2027-02-01', '08:00', '12:00'),
    shift(1, '2027-02-01', '13:00', '16:30'),
    shift(2, '2027-02-01', '10:00', '18:00'),
    shift(2, '2027-02-02', '10:00', '18:00'),
  ]

  it('sums the minutes of each person', () => {
    expect([...minutesByPerson(shifts)]).toEqual([
      [1, 450],
      [2, 960],
    ])
  })

  it('counts people, not shifts, per day', () => {
    expect([...peopleByDay(shifts)]).toEqual([
      ['2027-02-01', 2],
      ['2027-02-02', 1],
    ])
  })

  it('groups shifts by person and day in time order', () => {
    const cells = byCell([...shifts].reverse())
    expect(cells.get('1:2027-02-01')?.map((item) => item.start_time)).toEqual([
      '08:00:00',
      '13:00:00',
    ])
  })

  it('offers the most used times first', () => {
    const more = [
      shift(3, '2027-02-03', '08:00', '12:00'),
      shift(3, '2027-02-04', '10:00', '18:00'),
    ]
    expect(presets([...shifts, ...more], 2)).toEqual([
      { start: '10:00', end: '18:00' },
      { start: '08:00', end: '12:00' },
    ])
  })
})

describe('monthOpening and changeCells', () => {
  const hours: OpeningHours[] = [0, 1, 2, 3, 4, 5, 6].map((weekday) => ({
    id: weekday + 1,
    weekday: weekday as OpeningHours['weekday'],
    opens_at: weekday === 5 ? '09:00:00' : '08:00:00',
    closes_at: weekday === 5 ? '15:00:00' : '19:00:00',
    is_closed: weekday === 6,
  }))
  const closedDays = [
    { id: 1, date: '2027-02-02', name: '', is_archived: false },
    { id: 2, date: '2027-02-03', name: '', is_archived: true },
  ]
  const opening = monthOpening(monthDays('2027-02'), hours, closedDays)

  it('knows the hours and the closed days', () => {
    expect(opening.get('2027-02-01')).toEqual({ start: '08:00', end: '19:00' })
    expect(opening.get('2027-02-02')).toBeNull()
    expect(opening.get('2027-02-03')).toEqual({ start: '08:00', end: '19:00' })
    expect(opening.get('2027-02-06')).toEqual({ start: '09:00', end: '15:00' })
    expect(opening.get('2027-02-07')).toBeNull()
  })

  const selection = [
    { person: 1, date: '2027-02-01' },
    { person: 1, date: '2027-02-06' },
    { person: 2, date: '2027-02-07' },
  ]

  it('fills the opening hours of each day and skips closed days', () => {
    expect(changeCells(selection, { kind: 'openingHours' }, opening)).toEqual([
      { staff_member: 1, date: '2027-02-01', shifts: [{ start_time: '08:00', end_time: '19:00' }] },
      { staff_member: 1, date: '2027-02-06', shifts: [{ start_time: '09:00', end_time: '15:00' }] },
    ])
  })

  it('sets times or clears', () => {
    const times = changeCells(
      selection.slice(0, 1),
      { kind: 'times', start: '10:00', end: '14:00' },
      opening,
    )
    expect(times[0].shifts).toEqual([{ start_time: '10:00', end_time: '14:00' }])
    expect(changeCells(selection, { kind: 'clear' }, opening).map((cell) => cell.shifts)).toEqual([
      [],
      [],
      [],
    ])
  })
})

describe('weeksOfMonth', () => {
  it('starts with the Monday before the first day', () => {
    expect(weeksOfMonth('2027-01')).toEqual([
      '2026-12-28',
      '2027-01-04',
      '2027-01-11',
      '2027-01-18',
      '2027-01-25',
    ])
    expect(weeksOfMonth('2027-02')).toHaveLength(4)
  })
})

describe('people and permissions', () => {
  const person = (id: number, is_active = true) => ({ id, is_active }) as StaffMember
  const me = (permissions: Me['permissions'], staff_member: number | null) =>
    ({ permissions, staff_member }) as Me

  it('edits everyone with edit_all_schedules and only oneself with edit_own_schedule', () => {
    expect(canEdit(me(['edit_all_schedules'], null), person(2))).toBe(true)
    expect(canEdit(me(['edit_own_schedule'], 1), person(1))).toBe(true)
    expect(canEdit(me(['edit_own_schedule'], 1), person(2))).toBe(false)
    expect(canEdit(me([], 1), person(1))).toBe(false)
    expect(canEdit(me(['edit_all_schedules'], null), person(2, false))).toBe(false)
  })

  it('shows inactive people only with shifts in the month', () => {
    const people = [person(1), person(2, false), person(3, false)]
    const viewer = me(['view_all_schedules'], null)
    const shown = scheduledPeople(viewer, people, [shift(3, '2027-02-01', '08:00', '12:00')])
    expect(shown.map((item) => item.id)).toEqual([1, 3])
  })

  it('shows only the own row without view_all_schedules', () => {
    const people = [person(1), person(2)]
    const ids = (permissions: Me['permissions'], own: number | null) =>
      scheduledPeople(me(permissions, own), people, []).map((item) => item.id)
    expect(ids(['edit_own_schedule'], 2)).toEqual([2])
    expect(ids(['edit_own_schedule'], null)).toEqual([])
    expect(ids(['edit_all_schedules'], null)).toEqual([1, 2])
  })
})

describe('cellErrors', () => {
  it('names the person and day of each error', () => {
    const cells = [
      { staff_member: 1, date: '2027-02-01', shifts: [] },
      { staff_member: 2, date: '2027-02-07', shifts: [] },
    ]
    const data = { cells: { '1': { shifts: ['W tym dniu salon jest zamknięty.'] } } }

    expect(cellErrors(data, cells, (cell) => `${cell.staff_member} ${cell.date}`)).toEqual([
      '2 2027-02-07: W tym dniu salon jest zamknięty.',
    ])
    expect(cellErrors({ month: ['x'] }, cells, () => '')).toEqual([])
  })
})

describe('areaCells', () => {
  const dates = ['2027-02-05', '2027-02-06', '2027-02-07', '2027-02-08', '2027-02-09']
  // Shown in this order; person 7 cannot be edited and the salon is closed on Sunday 7.02.
  const people = [4, 7, 2]
  const canSelect = ({ person, date }: { person: number; date: string }) =>
    person !== 7 && date !== '2027-02-07'
  const area = (from: [number, number], to: [number, number]) =>
    areaCells(
      {
        from: { person: from[0], date: dates[from[1]] },
        to: { person: to[0], date: dates[to[1]] },
      },
      people,
      dates,
      canSelect,
    )

  it('takes the days of one person between two cells', () => {
    expect(area([4, 0], [4, 1])).toEqual(['4:2027-02-05', '4:2027-02-06'])
    expect(area([4, 3], [4, 3])).toEqual(['4:2027-02-08'])
  })

  it('skips closed days, also inside the area', () => {
    expect(area([4, 1], [4, 3])).toEqual(['4:2027-02-06', '4:2027-02-08'])
  })

  it('takes the same days of every row and skips people who cannot be edited', () => {
    expect(area([4, 0], [2, 1])).toEqual([
      '4:2027-02-05',
      '4:2027-02-06',
      '2:2027-02-05',
      '2:2027-02-06',
    ])
  })

  it('works backwards', () => {
    expect(area([2, 4], [4, 1])).toEqual(area([4, 1], [2, 4]))
    expect(area([4, 3], [4, 0])).toEqual(area([4, 0], [4, 3]))
  })

  it('may end on a day or a person that cannot be selected', () => {
    expect(area([4, 1], [4, 2])).toEqual(['4:2027-02-06'])
    expect(area([4, 0], [7, 0])).toEqual(['4:2027-02-05'])
  })
})

describe('withCells', () => {
  it('adds to the selection or takes away from it', () => {
    const selected = new Set(['1:a', '1:b'])

    expect([...withCells(selected, ['1:b', '1:c'], true)]).toEqual(['1:a', '1:b', '1:c'])
    expect([...withCells(selected, ['1:b', '1:c'], false)]).toEqual(['1:a'])
    expect(selected.size).toBe(2)
  })
})

describe('chosenPerson', () => {
  it('reads the person from the address, and nothing else', () => {
    expect(chosenPerson(new URLSearchParams(personSearch(3)))).toBe(3)
    expect(chosenPerson(new URLSearchParams(personSearch(undefined)))).toBeUndefined()
    expect(chosenPerson(new URLSearchParams('?person=ania'))).toBeUndefined()
  })
})
