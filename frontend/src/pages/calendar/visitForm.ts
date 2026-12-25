import dayjs from 'dayjs'

import type {
  AddOn,
  Booking,
  CheckRequest,
  LastService,
  Me,
  ScheduleCalendar,
  Service,
  ServiceCategory,
  StaffMember,
  SuggestedReturn,
} from '../../api/generated/model'
import { APP_TIME_ZONE } from '../../lib/format'
import { addOnMinutes, addOnsAgain, type RowAddOn, rowAddOns } from './addOns'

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

/** "09:30" → "9:30", as the list of hours shows it. */
export function timeLabel(time: string): string {
  return time.replace(/^0/, '')
}

/** Whether a typed hour finds "9:30": "9", "9:3", "09:30", "9.30" and "930" do. */
export function matchesTime(label: string, typed: string): boolean {
  const wanted = typed
    .trim()
    .replace(/[.,\s]/g, ':')
    .replace(/^0(?=\d)/, '')
  if (/^\d{3,4}$/.test(wanted)) return label.replace(':', '').startsWith(wanted)
  return label.startsWith(/^\d{2}$/.test(wanted) ? `${wanted}:` : wanted)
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

/** What the row's search also finds (TEST-1): services its person does not do and others do. */
export function othersServices(
  services: readonly Service[],
  people: readonly Pick<StaffMember, 'services'>[],
  only: readonly number[] | undefined,
): Service[] {
  if (only === undefined) return []
  const done = new Set(people.flatMap((person) => person.services ?? []))
  return services.filter(
    (service) => !service.is_archived && done.has(service.id) && !only.includes(service.id),
  )
}

export function canBook(me: Me): boolean {
  return (
    me.permissions.includes('manage_own_bookings') || me.permissions.includes('manage_all_bookings')
  )
}

/** The people the user may book for: everyone with manage_all_bookings, only herself with
 * manage_own_bookings, and nobody without either. */
export function bookablePeople(people: readonly StaffMember[], me: Me): StaffMember[] {
  const active = people
    .filter((person) => person.is_active !== false && person.takes_bookings !== false)
    .sort((first, second) => first.position - second.position)
  if (me.permissions.includes('manage_all_bookings')) return active
  return active.filter((person) => canBook(me) && person.id === me.staff_member)
}

/** One service of the visit in the form (CAL-8, DECISIONS.md "Main calendar view"). */
export type ServiceRow = {
  /** Stable across reordering, for React. */
  key: number
  service: number | null
  person: number | null
  /** The person follows the service and the hour until the user picks one. */
  autoPerson: boolean
  /** "HH:mm" in the salon. */
  time: string | null
  /** With the add-ons. */
  minutes: number | null
  resource: number | null
  /** The price of the visit's row, else of the service; without the add-ons. */
  price: string | null
  priceMax: string | null
  /** The price was chosen for this visit, so it is saved instead of the price list's. */
  ownPrice?: boolean
  addOns?: RowAddOn[]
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

/** Rows without a time start when the one above ends. */
function fillTimes(rows: ServiceRow[]): ServiceRow[] {
  rows.forEach((row, index) => {
    const end = index > 0 ? rowEnd(rows[index - 1]) : null
    if (row.time === null && end !== null) rows[index] = { ...row, time: fromMinutes(end) }
  })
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
  if (oldEnd === null || newEnd === null || oldEnd === newEnd) return fillTimes(next)
  return fillTimes(moveChain(next, index, oldEnd, newEnd - oldEnd))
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
      addOns: rowAddOns(item),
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
      ...(row.addOns && {
        add_ons: row.addOns.map((addOn) => ({
          add_on: addOn.addOn,
          without_time: addOn.minutes === 0,
        })),
      }),
    })),
  }
}

/** What "Użyj" takes from the client's last visit with the service (UX-4). */
export function lastChanges(row: ServiceRow, last: LastService): Partial<ServiceRow> {
  const minutes = last.duration_minutes + addOnMinutes(row)
  return { minutes, price: last.price, priceMax: null, ownPrice: true }
}

/** Whether the row already has the last price and length, so there is nothing to use. */
export function sameAsLast(row: ServiceRow, last: LastService): boolean {
  return (
    row.minutes === last.duration_minutes + addOnMinutes(row) &&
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

function addOnCents(row: ServiceRow): number {
  return (row.addOns ?? []).reduce((sum, addOn) => sum + cents(addOn.price), 0)
}

/** What the add-ons of the service cost together, or null without any. */
export function addOnsPrice(row: ServiceRow): string | null {
  return row.addOns?.length ? (addOnCents(row) / 100).toFixed(2) : null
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
  const extras = rows.reduce((sum, row) => sum + addOnCents(row), 0)
  const price = rows.reduce((sum, row) => sum + cents(row.price ?? '0'), extras)
  const ranged = rows.some((row) => row.priceMax)
  const priceMax = rows.reduce((sum, row) => sum + cents(row.priceMax ?? row.price ?? '0'), extras)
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

/** The person of a row at a new hour: the same one while she is free, otherwise the first free
 * one who does the service, otherwise still the same. */
export function freePerson(
  service: number,
  current: number | null,
  people: readonly Pick<StaffMember, 'id' | 'services'>[],
  from: number,
  to: number,
  works: (person: number) => boolean,
  busy: readonly BusySpan[],
): number | null {
  const free = (id: number) =>
    works(id) && !busy.some((span) => span.person === id && span.from < to && from < span.to)
  if (current !== null && free(current)) return current
  const doing = people.filter((person) => (person.services ?? []).includes(service))
  return doing.find((person) => free(person.id))?.id ?? current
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

export type MissingField = 'client' | 'service' | 'person' | 'time' | 'minutes'

/** What the form still needs before it can be saved, in the order of the form. */
export function missingFields(filled: Record<MissingField, boolean>): MissingField[] {
  return (['client', 'service', 'person', 'time', 'minutes'] as const).filter(
    (field) => !filled[field],
  )
}

// "Umów ponownie" (CAL-11)

/** The visit's services with their add-ons, people, hours and resources for a new visit, at
 * today's prices. */
export function againRows(
  booking: Booking,
  services: readonly Service[],
  addOns: readonly AddOn[],
): ServiceRow[] {
  return rowsOf(booking).map((old) => {
    const row = { ...old, ...addOnsAgain(old, addOns) }
    const service = services.find((item) => item.id === row.service)
    return service
      ? { ...row, price: service.price, priceMax: service.price_max ?? null }
      : { ...row, price: null, priceMax: null }
  })
}

/** The day the visit's services suggest (RET-2), while it is still ahead; "today" is YYYY-MM-DD. */
export function offeredReturn(
  { suggested_return: suggested }: Pick<Booking, 'suggested_return'>,
  today: string,
): SuggestedReturn | null {
  return suggested && suggested.day >= today ? suggested : null
}
