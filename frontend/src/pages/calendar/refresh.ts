import type { Query } from '@tanstack/react-query'

/** What a changed visit changes: the visits themselves, who fits the free times, who should be
 * back and how many treatments of a karnet are booked. */
export function readsVisits({ queryKey }: Pick<Query, 'queryKey'>): boolean {
  const key = String(queryKey[0])
  const paths = [
    '/api/bookings/',
    '/api/waitlist/',
    '/api/returns/',
    '/api/packages/',
    '/api/treatment-records/',
    '/api/signed-forms/',
  ]
  return paths.some((path) => key.startsWith(path))
}
