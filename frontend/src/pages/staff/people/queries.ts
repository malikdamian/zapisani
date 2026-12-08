import { useQueryClient } from '@tanstack/react-query'

import { getStaffMembersListQueryKey } from '../../../api/generated/staff/staff'

export function useRefreshStaff() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: getStaffMembersListQueryKey() })
}
