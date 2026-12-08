import { useQueryClient } from '@tanstack/react-query'

import { getFinanceExpenseGroupsListQueryKey } from '../../../api/generated/finance/finance'

export function useRefreshExpenseGroups() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: getFinanceExpenseGroupsListQueryKey() })
}
