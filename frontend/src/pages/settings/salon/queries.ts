import { useQueryClient } from '@tanstack/react-query'

import { getSchedulingClosedDaysListQueryKey } from '../../../api/generated/scheduling/scheduling'

export function useRefreshClosedDays() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: getSchedulingClosedDaysListQueryKey() })
}
