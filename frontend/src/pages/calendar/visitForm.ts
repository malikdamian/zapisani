import dayjs from 'dayjs'

import type {
  Booking,
  CheckRequest,
  LastService,
  Me,
  ScheduleCalendar,
  Service,
  ServiceCategory,
  StaffMember,
} from '../../api/generated/model'
import { APP_TIME_ZONE } from '../../lib/format'

/** The visit form offers start times every 5 minutes (DECISIONS.md "Main calendar view"), at any
 * time of the day: one outside the opening hours gets the rule 3 warning (#170). */
const TIME_STEP = 5
const FIRST_TIME = 0
const LAST_TIME = 24 * 60

export type TimeOption = { value: string; label: string }

export function timeOptions(): TimeOption[] {
  const options: TimeOption[] = []
  for (let minutes = FIRST_TIME; minutes < LAST_TIME; minutes += TIME_STEP) {
    const hours = Math.floor(minutes / 60)
    const rest = String(minutes % 60).padStart(2, '0')
    options.push({ value: `${String(hours).padStart(2, '0')}:${rest}`, label: `${hours}:${rest}` })
  }
  return options
}

/** "2027-03-15" and "09:30" in the salon as an ISO moment, whatever the device's time zone. */
export function startsAt(day: string, time: string): string {
  return dayjs.tz(`${day}T${time}`, APP_TIME_ZONE).toISOString()
}

/** "10:45" for a visit from 9:30 lasting 75 minutes. */
export function endLabel(day: string, time: string, minutes: number): string {
  return dayjs(`${day}T${time}`).add(minutes, 'minute').format('H:mm')
}

/** Lower case without Polish letters, so "pedi" finds "Pedicure" and "zel" finds "Żel". */
export function fold(text: string): string {
  return text
    .toLocaleLowerCase('pl')
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .replace(/ł/g, 'l')
}

export type ServiceGroup = { category: ServiceCategory; services: Service[] }

/** Active services matching the search by their or their category's name, by category. */
export function serviceGroups(
  categories: readonly ServiceCategory[],
  services: readonly Service[],
  query: string,
  only?: readonly number[],
): ServiceGroup[] {
  const wanted = fold(query.trim())
  return categories
    .filter((category) => !category.is_archived)
    .map((category) => ({
      category,
      services: services.filter(
        (service) =>
          service.category === category.id &&
          !service.is_archived &&
          (only === undefined || only.includes(service.id)) &&
          (!wanted || fold(service.name).includes(wanted) || fold(category.name).includes(wanted)),
      ),
    }))
    .filter((group) => group.services.length > 0)
}

/**
 * The services a row lists (FIX-2): only those of its person, so another person's services are
 * not offered by mistake; undefined lists all of them. The row's own service stays listed, e.g. a
 * visit booked again after the person stopped doing it.
 */
export function rowServiceIds(
  person: Pick<StaffMember, 'services'> | undefined,
  service: number | null,
  showAll: boolean,
): readonly number[] | undefined {
  if (!person || showAll) return undefined
  const own = person.services ?? []
  return service === null || own.includes(service) ? own : [...own, service]
}

export function canBook(me: Me): boolean {
  return (
    me.permissions.includes('manage_own_bookings') || me.permissions.includes('manage_all_bookings')
  )
}

/** The people the user may book for: everyone with manage_all_bookings, otherwise herself. */
export function bookablePeople(people: readonly StaffMember[], me: Me): StaffMember[] {
  const active = people
    .filter((person) => person.is_active !== false && person.takes_bookings !== false)
    .sort((first, second) => first.position - second.position)
  if (me.permissions.includes('manage_all_bookings')) return active
  return active.filter((person) => person.id === me.staff_member)
}

/** One service of the visit in the form (CAL-8, DECISIONS.md "Main calendar view"). */
export type ServiceRow = {
  /** Stable across reordering, for React. */
  key: number
  service: number | null
  person: number | null
  /** A new row's person follows its service until the user picks one. */
  autoPerson: boolean
  /** "HH:mm" in the salon. */
  time: string | null
  minutes: number | null
  resource: number | null
  /** The price of the visit's row, else of the service. */
  price: string | null
  priceMax: string | null
  /** The price was chosen for this visit, so it is saved instead of the price list's. */
  ownPrice?: boolean
}

const cents = (price: string) => Math.round(Number(price) * 100)

const LAST_START = LAST_TIME - TIME_STEP

export function toMinutes(time: string): number {
  const [hours, minutes] = time.split(':').map(Number)
  return hours * 60 + minutes
}

/** 615 → "10:15", kept within the day. */
export function fromMinutes(total: number): string {
  const clamped = Math.min(Math.max(total, FIRST_TIME), LAST_START)
  return `${String(Math.floor(clamped / 60)).padStart(2, '0')}:${String(clamped % 60).padStart(2, '0')}`
}

export function rowEnd(row: Pick<ServiceRow, 'time' | 'minutes'>): number | null {
  return row.time === null || row.minutes === null ? null : toMinutes(row.time) + row.minutes
}

/** Moves the rows after ``index`` that followed back to back from ``end`` by ``delta``. */
function moveChain(rows: ServiceRow[], index: number, end: number, delta: number): ServiceRow[] {
  let chainEnd = end
  for (let next = index + 1; next < rows.length; next += 1) {
    const row = rows[next]
    if (row.time === null || toMinutes(row.time) !== chainEnd) break
    const oldEnd = rowEnd(row)
    rows[next] = { ...row, time: fromMinutes(toMinutes(row.time) + delta) }
    if (oldEnd === null) break
    chainEnd = oldEnd
  }
  return rows
}

/** Changes one row; the rows below move with its end only while they were back to back, so a
 * gap the user set stays. */
export function changeRow(
  rows: readonly ServiceRow[],
  index: number,
  changes: Partial<ServiceRow>,
): ServiceRow[] {
  const next = [...rows]
  const before = rows[index]
  next[index] = { ...before, ...changes }
  const oldEnd = rowEnd(before)
  const newEnd = rowEnd(next[index])
  if (oldEnd === null || newEnd === null || oldEnd === newEnd) return next
  return moveChain(next, index, oldEnd, newEnd - oldEnd)
}

/** A row under the last one, starting when it ends, with the same person for now. */
export function addRow(rows: readonly ServiceRow[], key: number): ServiceRow[] {
  const last = rows.at(-1)
  const end = last ? rowEnd(last) : null
  return [
    ...rows,
    {
      key,
      service: null,
      person: last?.person ?? null,
      autoPerson: true,
      time: end === null ? (last?.time ?? null) : fromMinutes(end),
      minutes: null,
      resource: null,
      price: null,
      priceMax: null,
    },
  ]
}

/** Removes a row; the rows that followed it back to back move up into its time. */
export function removeRow(rows: readonly ServiceRow[], index: number): ServiceRow[] {
  if (rows.length <= 1) return [...rows]
  const removed = rows[index]
  const end = rowEnd(removed)
  const next = [...rows]
  if (end !== null && removed.minutes !== null) moveChain(next, index, end, -removed.minutes)
  next.splice(index, 1)
  return next
}

/** Puts a row before the one above it. Back to back rows keep following each other; otherwise
 * each place keeps its start. */
export function moveRowUp(rows: readonly ServiceRow[], index: number): ServiceRow[] {
  if (index <= 0) return [...rows]
  const above = rows[index - 1]
  const row = rows[index]
  const aboveEnd = rowEnd(above)
  const chained = aboveEnd !== null && row.time !== null && toMinutes(row.time) === aboveEnd
  const first = { ...row, time: above.time }
  const firstEnd = rowEnd(first)
  const second = {
    ...above,
    time: chained && firstEnd !== null ? fromMinutes(firstEnd) : row.time,
  }
  const next = [...rows]
  next[index - 1] = first
  next[index] = second
  return next
}

/** The rows of a visit being edited, in the order of their starts. */
export function rowsOf(booking: Booking): ServiceRow[] {
  return [...booking.items]
    .sort((first, second) => first.starts_at.localeCompare(second.starts_at))
    .map((item, index) => ({
      key: index,
      service: item.service,
      person: item.staff_member,
      autoPerson: false,
      time: dayjs(item.starts_at).tz(APP_TIME_ZONE).format('HH:mm'),
      minutes: item.duration_minutes,
      resource: item.resource ?? null,
      price: item.price,
      priceMax: item.price_max ?? null,
    }))
}

/** The body of the live check, or null while a row lacks something it needs. */
export function checkRequest(day: string, rows: readonly ServiceRow[]): CheckRequest | null {
  if (rows.some((row) => !row.service || !row.person || !row.time || !row.minutes)) return null
  return {
    items: rows.map((row) => ({
      service: row.service as number,
      staff_member: row.person as number,
      starts_at: startsAt(day, row.time as string),
      duration_minutes: row.minutes as number,
      resource: row.resource,
      ...(row.ownPrice && row.price !== null ? { price: row.price } : {}),
    })),
  }
}

/** What "Użyj" takes from the client's last visit with the service (UX-4). */
export function lastChanges(last: LastService): Partial<ServiceRow> {
  return { minutes: last.duration_minutes, price: last.price, priceMax: null, ownPrice: true }
}

/** Whether the row already has the last price and length, so there is nothing to use. */
export function sameAsLast(row: ServiceRow, last: LastService): boolean {
  return (
    row.minutes === last.duration_minutes &&
    row.priceMax === null &&
    row.price !== null &&
    cents(row.price) === cents(last.price)
  )
}

/** "14.11", or "14.11.2025" for another year. */
export function lastDay(last: LastService, today: Date): string {
  const day = dayjs(last.starts_at).tz(APP_TIME_ZONE)
  return day.format(day.isSame(dayjs(today).tz(APP_TIME_ZONE), 'year') ? 'D.MM' : 'D.MM.YYYY')
}

export type VisitSummary = {
  from: string
  to: string
  count: number
  price: string
  priceMax: string | null
}

/** "9:00", "11:45", 2 services and their prices, or null until every row has its time. */
export function visitSummary(rows: readonly ServiceRow[]): VisitSummary | null {
  const ends = rows.map(rowEnd)
  if (rows.length === 0 || ends.some((end) => end === null)) return null
  const starts = rows.map((row) => toMinutes(row.time as string))
  const label = (total: number) =>
    `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
  const price = rows.reduce((sum, row) => sum + cents(row.price ?? '0'), 0)
  const ranged = rows.some((row) => row.priceMax)
  const priceMax = rows.reduce((sum, row) => sum + cents(row.priceMax ?? row.price ?? '0'), 0)
  return {
    from: label(Math.min(...starts)),
    to: label(Math.max(...(ends as number[]))),
    count: rows.length,
    price: (price / 100).toFixed(2),
    priceMax: ranged ? (priceMax / 100).toFixed(2) : null,
  }
}

/** Whether the person has a shift covering ``from``–``to`` (minutes of ``day``) and no absence. */
export function worksBetween(
  schedule: ScheduleCalendar | undefined,
  person: number,
  day: string,
  from: number,
  to: number,
): boolean {
  const absent = (schedule?.absences ?? []).some(
    (absence) =>
      absence.staff_member === person && absence.first_day <= day && day <= absence.last_day,
  )
  return (
    !absent &&
    (schedule?.shifts ?? []).some(
      (shift) =>
        shift.staff_member === person &&
        shift.date === day &&
        toMinutes(shift.start_time) <= from &&
        to <= toMinutes(shift.end_time),
    )
  )
}

export type BusySpan = { person: number; from: number; to: number }

/** The person of a new row: the one above if she does the service, otherwise the first person
 * who does it and is free then, otherwise the first who does it. */
export function choosePerson(
  service: number,
  above: number | null,
  people: readonly Pick<StaffMember, 'id' | 'services'>[],
  from: number,
  to: number,
  works: (person: number) => boolean,
  busy: readonly BusySpan[],
): number | null {
  const doing = people.filter((person) => (person.services ?? []).includes(service))
  if (above !== null && doing.some((person) => person.id === above)) return above
  const free = (id: number) =>
    works(id) && !busy.some((span) => span.person === id && span.from < to && from < span.to)
  return doing.find((person) => free(person.id))?.id ?? doing[0]?.id ?? above
}

/** First name and last name from a search for someone who is not in the base yet. */
export function nameFromSearch(query: string): { first_name: string; last_name: string } {
  if (/\d/.test(query)) return { first_name: '', last_name: '' }
  const [first = '', ...rest] = query.trim().split(/\s+/)
  return { first_name: first, last_name: rest.join(' ') }
}

export function phoneFromSearch(query: string): string {
  return query.replace(/\D/g, '').length >= 3 ? query.trim() : ''
}

/** The person a new visit starts with when no column was clicked: the logged-in person if she
 * works that day, else the first person working that day (UI review N3). */
export function defaultPerson(
  people: readonly Pick<StaffMember, 'id'>[],
  me: Pick<Me, 'staff_member'>,
  works: (person: number) => boolean,
): number | null {
  if (people.length === 1) return people[0].id
  const own = people.find((item) => item.id === me.staff_member)
  if (own && works(own.id)) return own.id
  return people.find((item) => works(item.id))?.id ?? null
}

export type MissingField = 'client' | 'service' | 'person' | 'time'

/** What the form still needs before it can be saved, in the order of the form. */
export function missingFields(filled: Record<MissingField, boolean>): MissingField[] {
  return (['client', 'service', 'person', 'time'] as const).filter((field) => !filled[field])
}

/** The nearest free starts as "HH:mm" in the salon's time zone: later than ``now``, at most
 * ``count``. */
export function nearestStarts(starts: readonly string[], now: Date, count = 5): string[] {
  return starts
    .filter((start) => new Date(start) > now)
    .slice(0, count)
    .map((start) => dayjs(start).tz(APP_TIME_ZONE).format('HH:mm'))
}

// "Umów ponownie" (CAL-11)

/** The visit's services, people, hours and resources for a new visit, at today's prices. */
export function againRows(booking: Booking, services: readonly Service[]): ServiceRow[] {
  return rowsOf(booking).map((row) => {
    const service = services.find((item) => item.id === row.service)
    return service
      ? { ...row, price: service.price, priceMax: service.price_max ?? null }
      : { ...row, price: null, priceMax: null }
  })
}
