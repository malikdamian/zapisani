import { useQueryClient } from '@tanstack/react-query'

import { getSchedulingTimeOffListQueryKey } from '../../../api/generated/scheduling/scheduling'

/** Refreshes every list of time off, the schedule grid's too. */
export function useRefreshTimeOff() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: getSchedulingTimeOffListQueryKey() })
}
