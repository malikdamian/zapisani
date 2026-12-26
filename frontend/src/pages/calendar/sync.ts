import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'

import { bookingsCalendarList } from '../../api/generated/bookings/bookings'
import { schedulingCalendarRetrieve } from '../../api/generated/scheduling/scheduling'
import type { Booking } from '../../api/generated/model'

/** ADR 008: the open calendar asks for changes every 15 seconds and when the tab gets focus. */
export const POLL_MS = 15_000
// The first poll starts a minute back, as this device's clock may differ from the server's.
const CLOCK_MARGIN_MS = 60_000
// A save that started earlier may commit later, so each poll looks a few seconds back; the
// versions already seen keep those visits from counting twice.
const OVERLAP_MS = 5_000

type Seen = Map<number, string>

/** Signing a form and opening a visit booked online do not change its version. */
export function versionOf(booking: Booking): string {
  return `${booking.version}/${booking.form_state ?? ''}/${booking.is_online_news}`
}

/** The visits whose version this device has not seen yet; remembers them as seen. */
export function freshChanges(seen: Seen, changes: readonly Booking[]): Booking[] {
  const fresh = changes.filter((booking) => seen.get(booking.id) !== versionOf(booking))
  for (const booking of changes) seen.set(booking.id, versionOf(booking))
  return fresh
}

/** Where the next poll starts: a little before the newest change, never earlier than now. */
export function nextSince(changes: readonly Booking[], current: string): string {
  const newest = Math.max(...changes.map((booking) => new Date(booking.updated_at).getTime()))
  const next = newest - OVERLAP_MS
  return Number.isFinite(next) && next > new Date(current).getTime()
    ? new Date(next).toISOString()
    : current
}

/** Keeps the shown range up to date with the other devices (CAL-6). */
export function useCalendarSync(loaded: readonly Booking[] | undefined) {
  const queryClient = useQueryClient()
  const seen = useRef<Seen>(new Map())
  const since = useRef<string | null>(null)

  useEffect(() => {
    for (const booking of loaded ?? []) seen.current.set(booking.id, versionOf(booking))
  }, [loaded])

  useQuery({
    queryKey: ['calendar-sync'],
    queryFn: async ({ signal }) => {
      since.current ??= new Date(Date.now() - CLOCK_MARGIN_MS).toISOString()
      const changes = await bookingsCalendarList({ changed_since: since.current }, { signal })
      if (freshChanges(seen.current, changes).length > 0) {
        await queryClient.invalidateQueries({
          predicate: ({ queryKey }) => {
            const params = queryKey[1] as { start?: string } | undefined
            return (
              (queryKey[0] === '/api/bookings/calendar/' && params?.start !== undefined) ||
              queryKey[0] === '/api/bookings/month/' ||
              queryKey[0] === '/api/bookings/online-news/' ||
              String(queryKey[0]).endsWith('/forms/') ||
              String(queryKey[0]).startsWith('/api/waitlist/')
            )
          },
        })
      }
      since.current = nextSince(changes, since.current)
      return changes.length
    },
    refetchInterval: POLL_MS,
    refetchOnWindowFocus: 'always',
    meta: { errorHandledInline: true },
  })

  // Blocks (BLK-2): any changed block reads the shown range's schedule again.
  const blocksSince = useRef<string | null>(null)
  useQuery({
    queryKey: ['calendar-sync-blocks'],
    queryFn: async ({ signal }) => {
      blocksSince.current ??= new Date(Date.now() - CLOCK_MARGIN_MS).toISOString()
      const { changed_blocks: changed } = await schedulingCalendarRetrieve(
        { changed_since: blocksSince.current },
        { signal },
      )
      if (changed.length > 0) {
        await queryClient.invalidateQueries({
          predicate: ({ queryKey }) =>
            queryKey[0] === '/api/scheduling/calendar/' || queryKey[0] === '/api/bookings/month/',
        })
        const newest = Math.max(...changed.map((block) => new Date(block.updated_at).getTime()))
        blocksSince.current = new Date(newest).toISOString()
      }
      return changed.length
    },
    refetchInterval: POLL_MS,
    refetchOnWindowFocus: 'always',
    meta: { errorHandledInline: true },
  })
}
