import dayjs from 'dayjs'

import type {
  ClosedDay,
  Me,
  OpeningHours,
  ShiftCellRequest,
  StaffMember,
  WorkShift,
} from '../../../api/generated/model'

/** A day of the month; ``weekday`` 0 is Monday, as in the backend. */
export type Day = { date: string; day: number; weekday: number }

export function monthDays(month: string): Day[] {
  const first = dayjs(`${month}-01`)
  return Array.from({ length: first.daysInMonth() }, (_, index) => {
    const date = first.add(index, 'day')
    return { date: date.format('YYYY-MM-DD'), day: index + 1, weekday: (date.day() + 6) % 7 }
  })
}

export function addMonths(month: string, step: number): string {
  return dayjs(`${month}-01`).add(step, 'month').format('YYYY-MM')
}

/** "08:30:00" → "08:30". */
export const shortTime = (time: string) => time.slice(0, 5)

export function toMinutes(time: string): number {
  const [hours, minutes] = time.split(':').map(Number)
  return hours * 60 + minutes
}

/** "08:00:00" → "8", "16:30:00" → "16:30". */
export function hourLabel(time: string): string {
  const [hours, minutes] = time.split(':')
  return minutes === '00' ? String(Number(hours)) : `${Number(hours)}:${minutes}`
}

/** "08:00:00", "16:30:00" → "8–16:30". */
export function shiftLabel(start: string, end: string): string {
  return `${hourLabel(start)}–${hourLabel(end)}`
}

export const cellKey = (person: number, date: string) => `${person}:${date}`

/** The shifts of each person and day, by start. */
export function byCell(shifts: readonly WorkShift[]): Map<string, WorkShift[]> {
  const cells = new Map<string, WorkShift[]>()
  for (const shift of [...shifts].sort((a, b) => a.start_time.localeCompare(b.start_time))) {
    const key = cellKey(shift.staff_member, shift.date)
    cells.set(key, [...(cells.get(key) ?? []), shift])
  }
  return cells
}

const length = (shift: WorkShift) => toMinutes(shift.end_time) - toMinutes(shift.start_time)

export function minutesByPerson(shifts: readonly WorkShift[]): Map<number, number> {
  const totals = new Map<number, number>()
  for (const shift of shifts) {
    totals.set(shift.staff_member, (totals.get(shift.staff_member) ?? 0) + length(shift))
  }
  return totals
}

export function peopleByDay(shifts: readonly WorkShift[]): Map<string, number> {
  const people = new Map<string, Set<number>>()
  for (const shift of shifts) {
    people.set(shift.date, (people.get(shift.date) ?? new Set()).add(shift.staff_member))
  }
  return new Map([...people].map(([date, ids]) => [date, ids.size]))
}

export type Times = { start: string; end: string }

/** The salon's hours on each day of the month; null when it is closed. */
export function monthOpening(
  days: readonly Day[],
  hours: readonly OpeningHours[],
  closedDays: readonly ClosedDay[],
): Map<string, Times | null> {
  const closed = new Set(closedDays.filter((day) => !day.is_archived).map((day) => day.date))
  const weekly = new Map(hours.map((row) => [row.weekday as number, row]))
  return new Map(
    days.map((day) => {
      const row = weekly.get(day.weekday)
      const open = row && !row.is_closed && row.opens_at && row.closes_at && !closed.has(day.date)
      return [
        day.date,
        open ? { start: shortTime(row.opens_at ?? ''), end: shortTime(row.closes_at ?? '') } : null,
      ]
    }),
  )
}

/** The shift times used most often this month, most used first. */
export function presets(shifts: readonly WorkShift[], limit = 3): Times[] {
  const counts = new Map<string, number>()
  for (const shift of shifts) {
    const key = `${shortTime(shift.start_time)}-${shortTime(shift.end_time)}`
    counts.set(key, (counts.get(key) ?? 0) + 1)
  }
  return [...counts]
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .slice(0, limit)
    .map(([key]) => {
      const [start, end] = key.split('-')
      return { start, end }
    })
}

export type Cell = { person: number; date: string }

/** Two corners of a rectangle of the grid, in any order. */
export type Area = { from: Cell; to: Cell }

/** The keys of the cells between the two corners, without those that cannot be selected.
 * ``people`` and ``dates`` are the rows and columns in the order they are shown. */
export function areaCells(
  { from, to }: Area,
  people: readonly number[],
  dates: readonly string[],
  canSelect: (cell: Cell) => boolean,
): string[] {
  const between = <T>(items: readonly T[], one: T, other: T): readonly T[] => {
    const ends = [items.indexOf(one), items.indexOf(other)]
    return ends.includes(-1) ? [] : items.slice(Math.min(...ends), Math.max(...ends) + 1)
  }
  const columns = between(dates, from.date, to.date)
  return between(people, from.person, to.person).flatMap((person) =>
    columns.filter((date) => canSelect({ person, date })).map((date) => cellKey(person, date)),
  )
}

/** The selection with these cells added or taken away. */
export function withCells(
  selected: ReadonlySet<string>,
  keys: readonly string[],
  add: boolean,
): ReadonlySet<string> {
  const next = new Set(selected)
  for (const key of keys) {
    if (add) next.add(key)
    else next.delete(key)
  }
  return next
}

/** What to put in the selected days: nothing, the opening hours of each day, or set times. */
export type Fill = { kind: 'clear' } | { kind: 'openingHours' } | ({ kind: 'times' } & Times)

export function changeCells(
  selection: readonly Cell[],
  fill: Fill,
  opening: ReadonlyMap<string, Times | null>,
): ShiftCellRequest[] {
  return selection.flatMap(({ person, date }) => {
    const times =
      fill.kind === 'times' ? fill : fill.kind === 'openingHours' ? opening.get(date) : null
    if (fill.kind !== 'clear' && !times) return []
    return [
      {
        staff_member: person,
        date,
        shifts: times ? [{ start_time: times.start, end_time: times.end }] : [],
      },
    ]
  })
}

/** The Mondays of the weeks that have a day in the month. */
export function weeksOfMonth(month: string): string[] {
  const first = dayjs(`${month}-01`)
  let monday = first.subtract((first.day() + 6) % 7, 'day')
  const weeks = []
  while (monday.isBefore(first.endOf('month'))) {
    weeks.push(monday.format('YYYY-MM-DD'))
    monday = monday.add(7, 'day')
  }
  return weeks
}

/** Whether the logged-in person may change this person's shifts (the backend checks it too). */
export function canEdit(me: Me, person: StaffMember): boolean {
  if (!person.is_active) return false
  if (me.permissions.includes('edit_all_schedules')) return true
  return me.permissions.includes('edit_own_schedule') && me.staff_member === person.id
}

/** Whether the user sees everyone's shifts and days off; others see only their own row. */
export const seesAllSchedules = (me: Me) =>
  me.permissions.includes('view_all_schedules') || me.permissions.includes('edit_all_schedules')

/** The people in the grid: the active ones, and others who have shifts in the month. Without
 * ``view_all_schedules`` only the user's own person. */
export function scheduledPeople(
  me: Me,
  people: readonly StaffMember[],
  shifts: readonly WorkShift[],
): StaffMember[] {
  const planned = new Set(shifts.map((shift) => shift.staff_member))
  return people.filter(
    (person) =>
      (person.is_active || planned.has(person.id)) &&
      (seesAllSchedules(me) || person.id === me.staff_member),
  )
}

/** "{cells: {"0": {"shifts": ["..."]}}}" → one line per day, with who and when. */
export function cellErrors(
  data: unknown,
  cells: readonly ShiftCellRequest[],
  describe: (cell: ShiftCellRequest) => string,
): string[] {
  if (typeof data !== 'object' || data === null || !('cells' in data)) return []
  const errors = (data as { cells: unknown }).cells
  if (typeof errors !== 'object' || errors === null) return []
  return Object.entries(errors).flatMap(([index, fields]) => {
    const cell = cells[Number(index)]
    const messages = Object.values(fields as Record<string, string[]>).flat()
    return cell ? [`${describe(cell)}: ${messages.join(' ')}`] : []
  })
}

/** The person chosen in Grafik, kept in the address ("?person=3"). */
export function chosenPerson(params: URLSearchParams): number | undefined {
  const id = Number(params.get('person'))
  return Number.isInteger(id) && id > 0 ? id : undefined
}

export const personSearch = (person: number | undefined) => (person ? `?person=${person}` : '')

export const fullName = (person: StaffMember) => `${person.first_name} ${person.last_name}`.trim()
