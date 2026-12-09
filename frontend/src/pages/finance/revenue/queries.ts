import { useQueryClient } from '@tanstack/react-query'

// Revenue, its summary and the revenue sources.
const PREFIX = '/api/finance/revenue'

export function useRefreshRevenue() {
  const queryClient = useQueryClient()
  return () =>
    queryClient.invalidateQueries({
      predicate: ({ queryKey: [key] }) => typeof key === 'string' && key.startsWith(PREFIX),
    })
}
