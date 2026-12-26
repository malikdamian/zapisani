import type { UseQueryResult } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { dayjsLocalizer } from 'react-big-calendar'
import type { CSSProperties } from 'react'

import type {
  BlockOccurrence,
  Booking,
  BookingItem,
  BookingItemAddOn,
  BookingStatusEnum,
  Me,
  ScheduleCalendar,
  TimeOffKindEnum,
  StaffMember,
  VisitFormStateEnum,
} from '../../api/generated/model'
import { APP_TIME_ZONE } from '../../lib/format'

export type CalendarView = 'day' | 'week' | 'month'
export const STATUS_FILTERS = ['all', 'active', 'completed', 'cancelled', 'noForm'] as const
export type StatusFilter = (typeof STATUS_FILTERS)[number]

/** What the calendar remembers for each person; it always opens on today. */
export type CalendarPrefs = {
  view: CalendarView
  filter: StatusFilter
  /** People left out of the day view; new people show by default. */
  hidden: number[]
  /** The person of the week view. */
  person: number | null
  /** The person of the month view; null shows everyone. */
  monthPerson: number | null
  /** The right column with the month picker; the date in the header opens it too (UXR-2). */
  sidePanel: boolean
}

export const DEFAULT_PREFS: CalendarPrefs = {
  view: 'day',
  filter: 'all',
  hidden: [],
  person: null,
  monthPerson: null,
  sidePanel: false,
}

const ACTIVE: readonly BookingStatusEnum[] = ['scheduled', 'confirmed', 'completed']
// Visits from a few minutes long still get a readable tile.
const SHORT_VISIT_MINUTES = 45
// The usual opening, for a range when the salon is closed every day.
const DEFAULT_HOURS = ['08:00:00', '19:00:00'] as const

// Prefs saved before version 2 had "Aktywne" as the default filter; they move to "Wszystkie"
// once (FIX-1), and a later choice of "Aktywne" stays. Version 3 hides the month column once.
const PREFS_VERSION = 3

function prefsKey(userId: number): string {
  return `zapisani.calendar.${userId}`
}

export function loadPrefs(userId: number, storage: Storage = localStorage): CalendarPrefs {
  try {
    const saved: unknown = JSON.parse(storage.getItem(prefsKey(userId)) ?? '{}')
    if (typeof saved !== 'object' || saved === null) return DEFAULT_PREFS
    const values = saved as Partial<CalendarPrefs> & { version?: number }
    const version = values.version ?? 1
    const filter = STATUS_FILTERS.includes(values.filter as StatusFilter)
      ? (values.filter as StatusFilter)
      : DEFAULT_PREFS.filter
    return {
      view: values.view === 'week' || values.view === 'month' ? values.view : 'day',
      filter: version < 2 && filter === 'active' ? 'all' : filter,
      hidden: Array.isArray(values.hidden)
        ? values.hidden.filter((id): id is number => typeof id === 'number')
        : [],
      person: typeof values.person === 'number' ? values.person : null,
      monthPerson: typeof values.monthPerson === 'number' ? values.monthPerson : null,
      sidePanel: version >= 3 && values.sidePanel === true,
    }
  } catch {
    return DEFAULT_PREFS
  }
}

export function savePrefs(userId: number, prefs: CalendarPrefs, storage: Storage = localStorage) {
  storage.setItem(prefsKey(userId), JSON.stringify({ ...prefs, version: PREFS_VERSION }))
}

export function isActive(status: BookingStatusEnum): boolean {
  return ACTIVE.includes(status)
}

export function matchesFilter(
  { status, form_state: form }: Pick<Booking, 'status' | 'form_state'>,
  filter: StatusFilter,
): boolean {
  switch (filter) {
    case 'noForm':
      return form === 'missing' || form === 'waiting' || form === 'needs_guardian'
    case 'all':
      return status !== 'deleted'
    case 'active':
      return isActive(status)
    case 'completed':
      return status === 'completed'
    case 'cancelled':
      return !isActive(status) && status !== 'deleted'
  }
}

/** The colour of the status bar, as in the mockup legend. */
export function statusColor(status: BookingStatusEnum): string {
  if (status === 'scheduled') return 'blue'
  if (status === 'confirmed') return 'green'
  if (status === 'completed') return 'gray'
  return 'red'
}

/** First and last day ("YYYY-MM-DD") the view shows; a week runs Monday to Sunday, and a month
 * shows the whole weeks of its days (at most six). */
export function viewRange(date: Date, view: CalendarView): [string, string] {
  const day = dayjs(date)
  if (view === 'day') return [day.format('YYYY-MM-DD'), day.format('YYYY-MM-DD')]
  const first = view === 'month' ? day.startOf('month') : day
  const last = view === 'month' ? day.endOf('month') : day
  const monday = first.subtract((first.day() + 6) % 7, 'day')
  const sunday = last.add((7 - last.day()) % 7, 'day')
  return [monday.format('YYYY-MM-DD'), sunday.format('YYYY-MM-DD')]
}

export function shiftDate(date: Date, view: CalendarView, steps: number): Date {
  return dayjs(date).add(steps, view).toDate()
}

export const calendarLocalizer = dayjsLocalizer(dayjs)
// The dayjs localizer parses merged times through dayjs.tz, which reads them as UTC and moves the
// grid by the UTC offset (#170). Calendar times are local wall-clock dates, so merge locally.
calendarLocalizer.merge = (date, time) =>
  date && time
    ? dayjs(date)
        .startOf('day')
        .hour(time.getHours())
        .minute(time.getMinutes())
        .second(0)
        .millisecond(0)
        .toDate()
    : null

const DAY_MINUTES = 24 * 60

/** "08:30:00" → minutes after midnight. */
function minutesOf(time: string): number {
  const [hours, minutes] = time.split(':').map(Number)
  return hours * 60 + minutes
}

/** Minutes after midnight of a calendar time; an end at midnight is the end of the day. */
function eventMinutes(start: Date, moment: Date): number {
  return dayjs(moment).diff(dayjs(start).startOf('day'), 'minute')
}

/** The grid runs from the earliest to the latest of the opening hours, shifts and visits of the
 * days shown, whole hours (DECISIONS.md "Main calendar view"): a 20:00–22:00 visit before
 * Christmas makes its day run until 22:00, a normal day stays within the opening hours. */
export function gridBounds(
  schedule: ScheduleCalendar | undefined,
  date: Date,
  events: readonly { start: Date; end: Date }[] = [],
): [Date, Date] {
  const open = (schedule?.days ?? []).filter((day) => day.opens_at && day.closes_at)
  const starts = [
    ...open.map((day) => minutesOf(day.opens_at as string)),
    ...(schedule?.shifts ?? []).map((shift) => minutesOf(shift.start_time)),
    ...events.map((event) => eventMinutes(event.start, event.start)),
  ]
  const ends = [
    ...open.map((day) => minutesOf(day.closes_at as string)),
    ...(schedule?.shifts ?? []).map((shift) => minutesOf(shift.end_time)),
    ...events.map((event) => eventMinutes(event.start, event.end)),
  ]
  const first = starts.length ? Math.min(...starts) : minutesOf(DEFAULT_HOURS[0])
  const last = ends.length ? Math.max(...ends) : minutesOf(DEFAULT_HOURS[1])
  const day = dayjs(date).startOf('day')
  // react-big-calendar needs both ends on the same day: a day that runs until midnight ends at
  // 23:59.
  const end = Math.min(Math.ceil(last / 60) * 60, DAY_MINUTES - 1)
  return [day.add(Math.floor(first / 60) * 60, 'minute').toDate(), day.add(end, 'minute').toDate()]
}

/** The quarter of an hour at a point of a day column, given as the part of its height. */
export function slotStart(day: Date, [min, max]: readonly [Date, Date], part: number): Date {
  const first = dayjs(min).hour() * 60 + dayjs(min).minute()
  const last = dayjs(max).hour() * 60 + dayjs(max).minute()
  // The grid draws whole hours, also when the day ends at 23:59.
  const height = Math.ceil((last - first) / 60) * 60
  const minute = first + Math.floor((height * part) / 15) * 15
  return dayjs(day)
    .startOf('day')
    .minute(Math.min(Math.max(minute, first), first + height - 15))
    .toDate()
}

export type PersonDay = {
  /** Shifts as "9:00–17:00", empty when she does not work. */
  hours: string[]
  absent: boolean
  /** Only for planners and the person herself; others see "Nieobecność". */
  kind: TimeOffKindEnum | null
}

function shortTime(time: string): string {
  const [hours, minutes] = time.split(':')
  return `${Number(hours)}:${minutes}`
}

export function personDay(
  schedule: ScheduleCalendar | undefined,
  person: number,
  day: string,
): PersonDay {
  const absence = (schedule?.absences ?? []).find(
    (absence) =>
      absence.staff_member === person && absence.first_day <= day && day <= absence.last_day,
  )
  const hours = (schedule?.shifts ?? [])
    .filter((shift) => shift.staff_member === person && shift.date === day)
    .map((shift) => `${shortTime(shift.start_time)}–${shortTime(shift.end_time)}`)
  return { hours: absence ? [] : hours, absent: Boolean(absence), kind: absence?.kind ?? null }
}

export type LoadState = 'failed' | 'loading' | 'ready'

type LoadedQuery = Pick<
  UseQueryResult,
  'isError' | 'isPending' | 'isPlaceholderData' | 'fetchStatus'
>

/** Whether everything the calendar needs is there. Offline, a request waits without an error, so
 * a range that was never loaded counts as failed. */
export function loadState(queries: readonly LoadedQuery[]): LoadState {
  const offline = (query: LoadedQuery) =>
    query.fetchStatus === 'paused' && (query.isPending || query.isPlaceholderData)
  if (queries.some((query) => query.isError || offline(query))) return 'failed'
  return queries.some((query) => query.isPending) ? 'loading' : 'ready'
}

export type PhoneStatus =
  | { kind: 'closed'; name: string }
  | { kind: 'absent'; absence: TimeOffKindEnum | null }
  | { kind: 'shift'; hours: string[] }
  | { kind: 'notWorking' }

/** The address that opens a visit in the calendar, on its day. */
export function visitPath(booking: number, startsAt: string | Date): string {
  const day = dayjs(startsAt).tz(APP_TIME_ZONE).format('YYYY-MM-DD')
  return `/calendar?date=${day}&visit=${booking}`
}

/** The name of a day the salon is closed, e.g. a holiday; null on other days and without a name. */
export function closedDayName(schedule: ScheduleCalendar | undefined, day: string): string | null {
  const salon = schedule?.days.find((entry) => entry.date === day)
  return (salon && !salon.opens_at && salon.closed_day) || null
}

/** What the phone says about the person's day; null when the schedule does not cover the day. */
export function phoneStatus(
  schedule: ScheduleCalendar | undefined,
  person: number | undefined,
  day: string,
): PhoneStatus | null {
  const salon = schedule?.days.find((entry) => entry.date === day)
  if (!salon) return null
  if (!salon.opens_at) return { kind: 'closed', name: salon.closed_day ?? '' }
  if (person === undefined) return { kind: 'notWorking' }
  const own = personDay(schedule, person, day)
  if (own.absent) return { kind: 'absent', absence: own.kind }
  return own.hours.length > 0 ? { kind: 'shift', hours: own.hours } : { kind: 'notWorking' }
}

/** People in the day view: everyone who takes bookings, also without a shift or a visit that day
 * (FIX-1: nobody disappears when the view changes), except those the user hid. */
export function dayColumns(
  people: readonly StaffMember[],
  hidden: readonly number[],
): StaffMember[] {
  return people
    .filter((person) => person.is_active !== false && person.takes_bookings !== false)
    .filter((person) => !hidden.includes(person.id))
    .sort((first, second) => first.position - second.position)
}

/** Whether the person is away (approved time off) on the slot's day. */
export function isAbsent(
  schedule: ScheduleCalendar | undefined,
  person: number | undefined,
  slot: Date,
): boolean {
  return (
    person !== undefined && personDay(schedule, person, dayjs(slot).format('YYYY-MM-DD')).absent
  )
}

/** Whether a slot lies outside the person's work: closed salon, absence or no shift then. */
export function isOffTime(
  schedule: ScheduleCalendar | undefined,
  person: number | undefined,
  slot: Date,
): boolean {
  const day = dayjs(slot).format('YYYY-MM-DD')
  const salon = schedule?.days.find((entry) => entry.date === day)
  if (!salon?.opens_at) return true
  if (person === undefined) return false
  if (personDay(schedule, person, day).absent) return true
  const time = dayjs(slot).format('HH:mm:ss')
  return !(schedule?.shifts ?? []).some(
    (shift) =>
      shift.staff_member === person &&
      shift.date === day &&
      shift.start_time <= time &&
      time < shift.end_time,
  )
}

export type VisitEvent = {
  id: number
  start: Date
  end: Date
  resourceId: number
  booking: Booking
  item: BookingItem
  /** Short tiles show only the time and the client; the rest goes to a tooltip. */
  short: boolean
}

export function visitEvents(
  bookings: readonly Booking[],
  filter: StatusFilter,
  person?: number,
): VisitEvent[] {
  return bookings
    .filter((booking) => matchesFilter(booking, filter))
    .flatMap((booking) =>
      booking.items
        .filter((item) => person === undefined || item.staff_member === person)
        .map((item) => ({
          id: item.id,
          start: toCalendarTime(item.starts_at),
          end: toCalendarTime(item.ends_at),
          resourceId: item.staff_member,
          booking,
          item,
          short: item.duration_minutes < SHORT_VISIT_MINUTES,
        })),
    )
}

/** Active visits of a person that day, for the column header. */
export function visitCount(bookings: readonly Booking[], person: number): number {
  return bookings.filter(
    (booking) =>
      isActive(booking.status) && booking.items.some((item) => item.staff_member === person),
  ).length
}

export type CalendarEvent = VisitEvent & {
  serviceName: string
  /** The person's colour, the tile's background. */
  color: string
  /** The visit under the pointer, or null when it leaves. */
  onHover?: (booking: number | null) => void
  /** Its details are open in the panel, so it needs no tooltip. */
  opened: boolean
  icons: TileIcon[]
}

/** A visit for a person who does not see its details: every visit that takes place looks the same,
 * and only cancelled ones and no-shows stand out (UXR-8). */
export function plainVisit(booking: Booking): Booking {
  return isActive(booking.status) ? { ...booking, status: 'scheduled' } : booking
}

/** What a tile says with small icons (UX-3), the most important first. */
export const TILE_ICONS = [
  'alert',
  'formNotDone',
  'formToCheck',
  'formGuardian',
  'formMissing',
  'formWaiting',
  'overdue',
  'firstVisit',
  'online',
  'note',
  'confirmed',
  'paid',
  'formSigned',
] as const
export type TileIcon = (typeof TILE_ICONS)[number]
const MAX_ICONS = 3

const FORM_ICONS: Record<VisitFormStateEnum, TileIcon> = {
  missing: 'formMissing',
  waiting: 'formWaiting',
  needs_guardian: 'formGuardian',
  to_check: 'formToCheck',
  not_done: 'formNotDone',
  signed: 'formSigned',
}

/** The state of the consent form. A form is signed on the day of the visit, so before that day only
 * a missing parent is worth an icon. */
function formIcon(booking: Booking, now: Date): TileIcon | undefined {
  const start = booking.items[0]?.starts_at
  if (!booking.form_state || !start) return undefined
  const day = (date: string | Date) => dayjs(date).tz(APP_TIME_ZONE).format('YYYY-MM-DD')
  const icon = FORM_ICONS[booking.form_state]
  return icon === 'formMissing' && day(start) > day(now) ? undefined : icon
}

/** The form's icon is always there. Without the visit's details only it and the alert (UXR-8). */
export function tileIcons(
  booking: Booking,
  now: Date,
  { short = false, details = true } = {},
): TileIcon[] {
  const form = formIcon(booking, now)
  const withForm = (icons: readonly TileIcon[]) =>
    TILE_ICONS.filter((icon) => icon === form || icons.includes(icon))
  if (!details) return withForm(booking.client_info.alert ? ['alert'] : [])
  const active = isActive(booking.status)
  const open = booking.status === 'scheduled' || booking.status === 'confirmed'
  const end = visitEnd(booking)
  const shown: Partial<Record<TileIcon, boolean>> = {
    alert: Boolean(booking.client_info.alert),
    overdue: open && end !== undefined && new Date(end) < now,
    firstVisit: active && booking.first_visit,
    online: booking.source === 'online',
    note: Boolean(booking.note),
    confirmed: booking.status === 'confirmed',
    paid: Boolean(booking.sale),
  }
  return withForm(TILE_ICONS.filter((icon) => shown[icon]).slice(0, short ? 1 : MAX_ICONS))
}

/** Tile colours: the person's colour with a bar in the status colour (mockup "Kalendarz");
 * completed visits are dimmed, a no-show is clearly red and a cancelled visit pale (and struck
 * through by the tile), so the status shows without a legend. */
export function tileStyle(event: CalendarEvent): CSSProperties {
  const status = event.booking.status
  const active = isActive(status)
  const noShow = status === 'no_show'
  return {
    backgroundColor: active
      ? event.color
      : noShow
        ? 'var(--mantine-color-red-2)'
        : 'var(--mantine-color-red-0)',
    borderLeft: `4px solid var(--mantine-color-${statusColor(status)}-${noShow ? 8 : 6})`,
    color: 'var(--mantine-color-text)',
    opacity: status === 'completed' ? 0.55 : active || noShow ? 1 : 0.75,
  }
}

/** Cancelled visits are struck through; a no-show stays readable (it happened, in red). */
export function isStruckThrough(status: BookingStatusEnum): boolean {
  return !isActive(status) && status !== 'no_show'
}

/** The salon's wall time as a local Date. react-big-calendar draws in the browser's time zone,
 * which may differ from the salon's. */
export function toCalendarTime(value: string | Date): Date {
  return new Date(dayjs(value).tz(APP_TIME_ZONE).format('YYYY-MM-DDTHH:mm:ss'))
}

/** The real moment of a calendar slot, the reverse of `toCalendarTime`. */
export function fromCalendarTime(value: Date): Date {
  return dayjs.tz(dayjs(value).format('YYYY-MM-DDTHH:mm:ss'), APP_TIME_ZONE).toDate()
}

export function staffName(person: Pick<StaffMember, 'first_name' | 'last_name'>): string {
  return [person.first_name, person.last_name].filter(Boolean).join(' ')
}

// Shorter gaps are not worth a row on the phone.
const MIN_GAP_MINUTES = 15

export type AgendaEntry =
  | { kind: 'visit'; booking: Booking; item: BookingItem; start: Date; end: Date }
  | { kind: 'free'; start: Date; end: Date }
  | { kind: 'block'; block: BlockOccurrence; start: Date; end: Date }

/** A person's day on the phone: her visits and blocks in order, and the free time in her shifts
 * between the active ones (mockup "KalendarzTelefon"). */
export function dayAgenda(
  schedule: ScheduleCalendar | undefined,
  bookings: readonly Booking[],
  person: number,
  day: string,
  blocks: readonly BlockOccurrence[] = [],
): AgendaEntry[] {
  const visits: AgendaEntry[] = bookings
    .filter((booking) => booking.status !== 'deleted')
    .flatMap((booking) =>
      booking.items
        .filter((item) => item.staff_member === person)
        .map((item) => ({
          kind: 'visit' as const,
          booking,
          item,
          start: new Date(item.starts_at),
          end: new Date(item.ends_at),
        })),
    )
    .filter((entry) => dayjs(entry.start).tz(APP_TIME_ZONE).format('YYYY-MM-DD') === day)
  const blocked: AgendaEntry[] = blocks.map((block) => ({
    kind: 'block' as const,
    block,
    start: new Date(block.starts_at),
    end: new Date(block.ends_at),
  }))
  const busy = [
    ...visits.filter((entry) => entry.kind === 'visit' && isActive(entry.booking.status)),
    ...blocked,
  ].sort((first, second) => first.start.getTime() - second.start.getTime())
  const free: AgendaEntry[] = []
  if (!personDay(schedule, person, day).absent) {
    for (const shift of (schedule?.shifts ?? []).filter(
      (entry) => entry.staff_member === person && entry.date === day,
    )) {
      let from = dayjs.tz(`${day}T${shift.start_time}`, APP_TIME_ZONE).toDate()
      const until = dayjs.tz(`${day}T${shift.end_time}`, APP_TIME_ZONE).toDate()
      for (const entry of [...busy, { start: until, end: until }]) {
        const gapEnd = entry.start < until ? entry.start : until
        if (gapEnd.getTime() - from.getTime() >= MIN_GAP_MINUTES * 60_000) {
          free.push({ kind: 'free', start: from, end: gapEnd })
        }
        if (entry.end > from) from = entry.end
        if (from >= until) break
      }
    }
  }
  return [...visits, ...blocked, ...free].sort(
    (first, second) => first.start.getTime() - second.start.getTime(),
  )
}

/** The phone's person picker: the first name, or the full name when first names repeat. */
export function pickerName(
  person: Pick<StaffMember, 'id' | 'first_name' | 'last_name'>,
  people: readonly Pick<StaffMember, 'id' | 'first_name'>[],
): string {
  const same = people.some(
    (other) => other.id !== person.id && other.first_name === person.first_name,
  )
  return same ? staffName(person) : person.first_name
}

/** Whose day the calendar opens on (UI review N3): a staff member's own; for others the last
 * chosen person or themselves when working that day, else the first person working. */
export function startPerson(
  ids: readonly number[],
  me: Pick<Me, 'staff_member' | 'permissions'>,
  lastChosen: number | null,
  works: (person: number) => boolean,
): number | undefined {
  const own = me.staff_member != null && ids.includes(me.staff_member) ? me.staff_member : null
  if (own !== null && !me.permissions.includes('manage_all_bookings')) return own
  const known = (id: number | null): id is number => id !== null && ids.includes(id)
  for (const id of [lastChosen, own]) if (known(id) && works(id)) return id
  return ids.find(works) ?? (known(lastChosen) ? lastChosen : ids[0])
}

/** The services of a visit in the order of their starts (CAL-9). */
export function visitItems(booking: Pick<Booking, 'items'>): BookingItem[] {
  return [...booking.items].sort((first, second) =>
    first.starts_at === second.starts_at
      ? first.id - second.id
      : new Date(first.starts_at).getTime() - new Date(second.starts_at).getTime(),
  )
}

/** When the visit starts: its earliest service. */
export function visitStart(booking: Pick<Booking, 'items'>): string | undefined {
  return visitItems(booking)[0]?.starts_at
}

/** When the visit ends: its latest service, also for parallel services. */
export function visitEnd(booking: Pick<Booking, 'items'>): string | undefined {
  return booking.items.reduce<string | undefined>(
    (latest, item) =>
      latest === undefined || new Date(item.ends_at) > new Date(latest) ? item.ends_at : latest,
    undefined,
  )
}

/** "1/2" for a tile of a visit with several services, null for a visit with one. */
export function itemPart(booking: Pick<Booking, 'items'>, item: Pick<BookingItem, 'id'>) {
  if (booking.items.length < 2) return null
  const index = visitItems(booking).findIndex((part) => part.id === item.id)
  return { index: index + 1, count: booking.items.length }
}

/** What the client paid for a service of a checked-out visit; null before the checkout. */
export function chargedPrice(
  booking: Partial<Pick<Booking, 'sale'>>,
  item: Pick<BookingItem, 'id'>,
): string | null {
  return booking.sale?.items.find((entry) => entry.booking_item === item.id)?.price ?? null
}

/** The same for an add-on. */
export function chargedAddOn(
  booking: Partial<Pick<Booking, 'sale'>>,
  addOn: Pick<BookingItemAddOn, 'id'>,
): string | null {
  return booking.sale?.add_ons.find((entry) => entry.booking_add_on === addOn.id)?.price ?? null
}

/** The price of the visit's services and their add-ons: the charged one after the checkout, before
 * it a range when one of them has a range. */
export function visitPrice(booking: Pick<Booking, 'items'> & Partial<Pick<Booking, 'sale'>>): {
  price: string
  priceMax: string | null
} {
  const cents = (value: string | null) => Math.round(Number(value) * 100)
  const items = booking.items.flatMap((item) => {
    const charged = chargedPrice(booking, item)
    return [
      charged === null ? item : { price: charged, price_max: null },
      ...item.add_ons.map((addOn) => ({
        price: chargedAddOn(booking, addOn) ?? addOn.price,
        price_max: null,
      })),
    ]
  })
  const price = items.reduce((sum, item) => sum + cents(item.price), 0)
  const ranged = items.some((item) => item.price_max)
  const priceMax = items.reduce((sum, item) => sum + cents(item.price_max ?? item.price), 0)
  return {
    price: (price / 100).toFixed(2),
    priceMax: ranged ? (priceMax / 100).toFixed(2) : null,
  }
}

/** "Manicure hybrydowy + Lampa LED, pedicure hybrydowy": the services of a visit in one line. */
export function serviceList(
  booking: Pick<Booking, 'items'>,
  name: (service: number) => string,
): string {
  return visitItems(booking)
    .map((item, index) => {
      const text = [name(item.service), ...item.add_ons.map((addOn) => addOn.name)].join(' + ')
      // "RF twarz" keeps its capitals; "Pedicure" after a comma does not.
      const acronym = text.charAt(1) !== text.charAt(1).toLocaleLowerCase('pl')
      return index === 0 || acronym ? text : text.charAt(0).toLocaleLowerCase('pl') + text.slice(1)
    })
    .join(', ')
}

/** The people of a visit, each once, in the order of their services. */
export function visitPeople(booking: Pick<Booking, 'items'>): number[] {
  return [...new Set(visitItems(booking).map((item) => item.staff_member))]
}
