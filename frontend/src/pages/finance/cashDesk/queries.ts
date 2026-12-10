import { useQueryClient } from '@tanstack/react-query'

// The cash desk day, and the Finance lists and totals its entries also count in.
const PREFIXES = [
  '/api/finance/cash-desk',
  '/api/finance/revenue',
  '/api/finance/expenses',
  '/api/finance/dashboard',
]

export function useRefreshCashDesk() {
  const queryClient = useQueryClient()
  return () =>
    queryClient.invalidateQueries({
      predicate: ({ queryKey: [key] }) =>
        typeof key === 'string' && PREFIXES.some((prefix) => key.startsWith(prefix)),
    })
}
