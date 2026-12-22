import type { Query } from '@tanstack/react-query'

/** What a changed visit changes: the visits themselves and who fits the free times. */
export function readsVisits({ queryKey }: Pick<Query, 'queryKey'>): boolean {
  const key = String(queryKey[0])
  return key.startsWith('/api/bookings/') || key.startsWith('/api/waitlist/')
}
