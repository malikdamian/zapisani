import { useQueryClient } from '@tanstack/react-query'

import { getServicesCategoriesListQueryKey } from '../../../api/generated/services/services'
import { getStationsTypesListQueryKey } from '../../../api/generated/stations/stations'

/** Station types list the services that need them, so they refresh as well. */
export function useRefreshPriceList() {
  const queryClient = useQueryClient()
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: getServicesCategoriesListQueryKey() }),
      queryClient.invalidateQueries({ queryKey: getStationsTypesListQueryKey() }),
    ])
}
