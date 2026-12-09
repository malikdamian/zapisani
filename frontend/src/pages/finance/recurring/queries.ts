import { useQueryClient } from '@tanstack/react-query'

// Recurring expenses, their entries and, once one is confirmed, the expenses.
const PREFIXES = ['/api/finance/recurring-expense', '/api/finance/expenses/']

export function useRefreshRecurring() {
  const queryClient = useQueryClient()
  return () =>
    queryClient.invalidateQueries({
      predicate: ({ queryKey: [key] }) =>
        typeof key === 'string' && PREFIXES.some((prefix) => key.startsWith(prefix)),
    })
}
