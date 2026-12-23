import { useQueryClient } from '@tanstack/react-query'

// A sale of a karnet also changes Kasa, Przychody and the client's card.
const CHANGED = ['/api/packages/', '/api/finance/', '/api/sales/', '/api/bookings/']

export function useRefreshPackages() {
  const queryClient = useQueryClient()
  return () =>
    queryClient.invalidateQueries({
      predicate: (query) => CHANGED.some((path) => String(query.queryKey[0]).startsWith(path)),
    })
}
