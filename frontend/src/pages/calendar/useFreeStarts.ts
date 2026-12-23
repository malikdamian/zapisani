import { type QueryClient, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'

import { getBookingsFreeSlotsListQueryOptions } from '../../api/generated/bookings/bookings'
import type { CalendarShift, StaffMember } from '../../api/generated/model'
import { getSchedulingCalendarRetrieveQueryOptions } from '../../api/generated/scheduling/scheduling'
import { APP_TIME_ZONE } from '../../lib/format'
import { nearestStart, rowOffsets, visitStarts } from './freeStarts'
import type { ServiceRow } from './visitForm'

/** How far ahead the next free day is looked for, as "Sprawdź terminy" on the waitlist does. */
const DAYS_AHEAD = 14

/** A service of the visit that has everything a free start depends on. */
type Asked = {
  service: number
  person: number
  minutes: number
  offset: number
  /** The visit being changed, whose own time counts as free. */
  booking: number | undefined
}

function askedRows(rows: readonly ServiceRow[], booking: number | undefined): Asked[] {
  const offsets = rowOffsets(rows)
  return rows.flatMap(({ service, person, minutes }, index) =>
    service === null || person === null || !minutes
      ? []
      : [{ service, person, minutes, offset: offsets[index], booking }],
  )
}

function slotsQuery(asked: Asked, day: string, enabled = true) {
  return getBookingsFreeSlotsListQueryOptions(
    {
      staff_member: asked.person,
      service: asked.service,
      date: day,
      duration_minutes: asked.minutes,
      booking: asked.booking,
    },
    { query: { enabled, meta: { errorHandledInline: true } } },
  )
}

async function loadStarts(client: QueryClient, asked: readonly Asked[], day: string) {
  const slots = await Promise.all(asked.map((row) => client.fetchQuery(slotsQuery(row, day))))
  return visitStarts(
    asked.map((row, index) => ({
      offset: row.offset,
      starts: slots[index].map((slot) => slot.starts_at),
    })),
    new Date(),
  )
}

async function loadShifts(client: QueryClient, start: string, end: string) {
  const options = getSchedulingCalendarRetrieveQueryOptions({ start, end })
  return (await client.fetchQuery(options)).shifts
}

const worksOn = (shifts: readonly CalendarShift[], person: number, day: string) =>
  shifts.some((shift) => shift.staff_member === person && shift.date === day)

export type NextDay = { day: string; start: string }
export type OtherPerson = { person: number; start: string }

type Options = {
  enabled: boolean
  /** The visit being changed. */
  booking: number | undefined
  /** The chosen time is taken, so other days and people are offered next to the free starts. */
  taken: boolean
}

/** The free starts of the whole visit on ``day``, null until they are known, and when there are
 * none or the chosen one is taken, where else it fits: the next day of the same people and other
 * people the same day, as close to the chosen hour as they can. */
export function useFreeStarts(
  rows: readonly ServiceRow[],
  day: string,
  people: readonly StaffMember[],
  { enabled, booking, taken }: Options,
) {
  const client = useQueryClient()
  const asked = askedRows(rows, booking)
  const wanted = rows[0]?.time ?? null
  const slots = useQueries({ queries: asked.map((row) => slotsQuery(row, day, enabled)) })
  const loaded = enabled && asked.length > 0 && slots.every((query) => query.isSuccess)
  const starts = loaded
    ? visitStarts(
        asked.map((row, index) => ({
          offset: row.offset,
          starts: (slots[index].data ?? []).map((slot) => slot.starts_at),
        })),
        new Date(),
      )
    : null
  const none = starts !== null && starts.length === 0
  const elsewhere = none || (taken && starts !== null)
  const key = JSON.stringify(asked)

  const nextDay = useQuery({
    queryKey: ['/api/bookings/free-slots/', 'next-day', day, key],
    enabled: elsewhere,
    meta: { errorHandledInline: true },
    queryFn: async (): Promise<NextDay | null> => {
      const today = dayjs().tz(APP_TIME_ZONE).format('YYYY-MM-DD')
      const from = dayjs(day < today ? today : day)
      const date = (days: number) => from.add(days, 'day').format('YYYY-MM-DD')
      const shifts = await loadShifts(client, date(1), date(DAYS_AHEAD))
      for (let ahead = 1; ahead <= DAYS_AHEAD; ahead += 1) {
        const next = date(ahead)
        if (!asked.every((row) => worksOn(shifts, row.person, next))) continue
        const [start] = await loadStarts(client, asked, next)
        if (start) return { day: next, start }
      }
      return null
    },
  })

  // Only a visit of one person can go to another one as a whole.
  const [person] = asked.map((row) => row.person)
  const single = asked.every((row) => row.person === person)
  const candidates = single
    ? people.filter(
        (item) =>
          item.id !== person && asked.every((row) => (item.services ?? []).includes(row.service)),
      )
    : []
  const others = useQuery({
    queryKey: [
      '/api/bookings/free-slots/',
      'others',
      day,
      key,
      wanted,
      candidates.map((item) => item.id),
    ],
    enabled: elsewhere && candidates.length > 0,
    meta: { errorHandledInline: true },
    queryFn: async (): Promise<OtherPerson[]> => {
      const shifts = await loadShifts(client, day, day)
      const found = await Promise.all(
        candidates
          .filter((item) => worksOn(shifts, item.id, day))
          .map(async (item) => {
            const theirs = asked.map((row) => ({ ...row, person: item.id }))
            const start = nearestStart(await loadStarts(client, theirs, day), wanted)
            return start ? [{ person: item.id, start }] : []
          }),
      )
      return found.flat()
    },
  })

  return {
    starts,
    none,
    /** The one person of the visit, or null when several do it. */
    person: none && single ? person : null,
    nextDay: (elsewhere && nextDay.data) || null,
    others: (elsewhere && others.data) || [],
    searching: elsewhere && (nextDay.isFetching || others.isFetching),
  }
}
