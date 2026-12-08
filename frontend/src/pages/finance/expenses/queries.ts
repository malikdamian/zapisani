import { useQueryClient } from '@tanstack/react-query'

const EXPENSES = '/api/finance/expenses/'

/** The list, the totals and the supplier suggestions all change with an expense. */
export function useRefreshExpenses() {
  const queryClient = useQueryClient()
  return () =>
    queryClient.invalidateQueries({
      predicate: ({ queryKey: [key] }) => typeof key === 'string' && key.startsWith(EXPENSES),
    })
}
