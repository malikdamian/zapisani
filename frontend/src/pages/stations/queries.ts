import { useQueryClient } from '@tanstack/react-query'

import { getStationsTypesListQueryKey } from '../../api/generated/stations/stations'

export function useRefreshStationTypes() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: getStationsTypesListQueryKey() })
}
