import type { Query } from '@tanstack/react-query'

/** What a changed visit changes: the visits themselves, who fits the free times and how many
 * treatments of a karnet are booked. */
export function readsVisits({ queryKey }: Pick<Query, 'queryKey'>): boolean {
  const key = String(queryKey[0])
  return ['/api/bookings/', '/api/waitlist/', '/api/packages/'].some((path) => key.startsWith(path))
}
