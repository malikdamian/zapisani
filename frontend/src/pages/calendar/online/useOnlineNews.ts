import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'

import {
  useBookingsOnlineNewsList,
  useBookingsOnlineNewsSeenCreate,
} from '../../../api/generated/bookings/bookings'
import type { Booking } from '../../../api/generated/model'
import { seesEveryone } from '../../../auth/access'
import { useCurrentUser } from '../../../auth/useMe'

const PATHS = ['/api/bookings/online-news/', '/api/bookings/calendar/']

/** Visits that clients booked or cancelled online and nobody has opened. */
export function useOnlineNews({ refetchInterval }: { refetchInterval?: number } = {}) {
  const me = useCurrentUser()
  return useBookingsOnlineNewsList({
    query: {
      enabled: seesEveryone(me),
      refetchInterval,
      // Without an answer there is no tab; the page itself shows the error.
      meta: { errorHandledInline: true },
    },
  })
}

/** Takes visits off the list for everyone. */
export function useMarkSeen() {
  const queryClient = useQueryClient()
  const { mutate, isPending } = useBookingsOnlineNewsSeenCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: () =>
        queryClient.invalidateQueries({
          predicate: ({ queryKey }) => PATHS.includes(String(queryKey[0])),
        }),
    },
  })
  const markSeen = (bookings: readonly Booking[]) =>
    mutate({ data: { bookings: bookings.map(({ id, version }) => ({ id, version })) } })
  return { markSeen, isPending }
}

/** Opening a visit takes it off the list. What comes while its panel is already open does not
 * count: nobody may be looking at it. */
export function useSeenWhenOpened(booking: Booking) {
  const me = useCurrentUser()
  const { markSeen } = useMarkSeen()
  const opened = useRef<number | null>(null)
  useEffect(() => {
    if (opened.current === booking.id) return
    opened.current = booking.id
    if (booking.is_online_news && seesEveryone(me)) markSeen([booking])
  }, [booking, me, markSeen])
}
