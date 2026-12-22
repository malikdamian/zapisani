import dayjs from 'dayjs'
import { useQueryClient } from '@tanstack/react-query'

import type { WaitlistEntry, WaitlistEntryRequest } from '../../../api/generated/model'
import { APP_TIME_ZONE, formatDayMonth, formatWeekdayShort } from '../../../lib/format'
import type { NewClient, VisitClient } from '../newClient'

/** The parts of the day offered as chips (mockup "Dopisz"); "own" shows two hour fields. */
export const DAY_PARTS = ['any', 'morning', 'noon', 'afternoon', 'own'] as const
export type DayPart = (typeof DAY_PARTS)[number]

const PART_HOURS: Record<Exclude<DayPart, 'own'>, [string, string]> = {
  any: ['', ''],
  morning: ['', '12:00'],
  noon: ['12:00', '15:00'],
  afternoon: ['15:00', ''],
}

/** "Czeka do": 2 weeks, 4 weeks and about 3 months. */
export const WAIT_DAYS = [14, 28, 84] as const
export const DEFAULT_WAIT_DAYS = 28

/** What the form starts with: an entry to change, or what the visit form or a card knows. */
export type WaitlistDraft = {
  entry?: WaitlistEntry
  client?: VisitClient | null
  newClient?: NewClient | null
  service?: number | null
  minutes?: number | null
  person?: number | null
}

export type WaitlistForm = {
  service: number | null
  /** Null: the length of the service. */
  minutes: number | null
  /** Empty: anyone who does the service. */
  people: number[]
  from: string
  until: string
  weekdays: number[]
  part: DayPart
  /** "HH:mm" or empty; used with the part "own". */
  timeFrom: string
  timeTo: string
  note: string
}

export function addDays(day: string, days: number): string {
  return dayjs(day).add(days, 'day').format('YYYY-MM-DD')
}

const shortTime = (time: string | null | undefined) => (time ?? '').slice(0, 5)

/** The chip for two saved hours; hours no chip has are the client's own. */
export function partOf(timeFrom: string, timeTo: string): DayPart {
  const found = (Object.keys(PART_HOURS) as (keyof typeof PART_HOURS)[]).find(
    (part) => PART_HOURS[part][0] === timeFrom && PART_HOURS[part][1] === timeTo,
  )
  return found ?? 'own'
}

export function startForm(draft: WaitlistDraft, today: string): WaitlistForm {
  const { entry } = draft
  const timeFrom = shortTime(entry?.time_from)
  const timeTo = shortTime(entry?.time_to)
  return {
    service: entry?.service ?? draft.service ?? null,
    minutes: entry ? (entry.duration_minutes ?? null) : (draft.minutes ?? null),
    people: entry?.staff_members ?? (draft.person ? [draft.person] : []),
    from: entry?.date_from ?? today,
    until: entry?.date_to ?? addDays(today, DEFAULT_WAIT_DAYS),
    weekdays: entry?.weekdays ?? [],
    part: partOf(timeFrom, timeTo),
    timeFrom,
    timeTo,
    note: entry?.note ?? '',
  }
}

/** The hours the form means: a chip's, or the typed ones. */
export function formHours(form: WaitlistForm): [string, string] {
  return form.part === 'own' ? [form.timeFrom, form.timeTo] : PART_HOURS[form.part]
}

export type FormProblem = 'service' | 'hours' | 'days'

export function formProblems(form: WaitlistForm): FormProblem[] {
  const [from, to] = formHours(form)
  return [
    ...(form.service === null ? (['service'] as const) : []),
    ...(from && to && to <= from ? (['hours'] as const) : []),
    ...(form.until < form.from ? (['days'] as const) : []),
  ]
}

export function entryRequest(form: WaitlistForm, client: number): WaitlistEntryRequest {
  const [from, to] = formHours(form)
  return {
    client,
    service: form.service as number,
    duration_minutes: form.minutes,
    staff_members: form.people,
    date_from: form.from,
    date_to: form.until,
    weekdays: form.weekdays,
    time_from: from || null,
    time_to: to || null,
    note: form.note.trim(),
  }
}

/** "pn–pt" for three or more days in a row, else "śr, cz"; null when any day suits. */
export function weekdaysText(weekdays: readonly number[]): string | null {
  const days = [...weekdays].sort((first, second) => first - second)
  if (days.length === 0 || days.length === 7) return null
  const name = (day: number) => formatWeekdayShort(day).toLocaleLowerCase('pl')
  const inRow = days.every((day, index) => index === 0 || day === days[index - 1] + 1)
  return inRow && days.length > 2
    ? `${name(days[0])}–${name(days[days.length - 1])}`
    : days.map(name).join(', ')
}

/** The hours for a text: both ("9:00–13:00"), one side, or null when any hour suits. */
export type HoursText =
  { kind: 'range'; from: string; to: string } | { kind: 'after' | 'before'; time: string }

export function hoursText(
  timeFrom: string | null | undefined,
  timeTo: string | null | undefined,
): HoursText | null {
  const clean = (time: string) => time.replace(/^0(\d)/, '$1')
  const from = clean(shortTime(timeFrom))
  const to = clean(shortTime(timeTo))
  if (from && to) return { kind: 'range', from, to }
  if (from) return { kind: 'after', time: from }
  return to ? { kind: 'before', time: to } : null
}

/** "22.12–19.01". */
export function rangeText(from: string, to: string): string {
  return `${formatDayMonth(from)}–${formatDayMonth(to)}`
}

/** Whole days between two days of the salon's calendar. */
export function daysBetween(first: string, second: string): number {
  return dayjs(second).startOf('day').diff(dayjs(first).startOf('day'), 'day')
}

export function daysWaiting(entry: Pick<WaitlistEntry, 'created_at'>, today: string): number {
  return daysBetween(dayjs(entry.created_at).tz(APP_TIME_ZONE).format('YYYY-MM-DD'), today)
}

export type WaitlistFilters = {
  expired: boolean
  service: number | null
  /** Also shows entries for anyone. */
  person: number | null
}

export function shownEntries(
  entries: readonly WaitlistEntry[],
  filters: WaitlistFilters,
): WaitlistEntry[] {
  return entries.filter((entry) => {
    const people = entry.staff_members ?? []
    return (
      entry.is_expired === filters.expired &&
      (filters.service === null || entry.service === filters.service) &&
      (filters.person === null || people.length === 0 || people.includes(filters.person))
    )
  })
}

/** Every list of the waitlist: the page, the tab's count and the client card. */
export function useRefreshWaitlist() {
  const queryClient = useQueryClient()
  return () =>
    queryClient.invalidateQueries({
      predicate: (query) => String(query.queryKey[0]).startsWith('/api/waitlist/'),
    })
}
