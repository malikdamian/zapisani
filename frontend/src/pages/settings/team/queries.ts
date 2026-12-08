import { useQueryClient } from '@tanstack/react-query'

import type { InvitableRoleEnum, PermissionEnum } from '../../../api/generated/model'
import { getTeamMembershipsListQueryKey, useTeamRolesList } from '../../../api/generated/team/team'

type RoleDefaults = Record<InvitableRoleEnum, PermissionEnum[]>

/** Default permissions of each role a person can be given; undefined while loading. */
export function useRoleDefaults(): RoleDefaults | undefined {
  // The defaults change only with a new release.
  const { data } = useTeamRolesList({ query: { staleTime: Infinity } })
  return data
    ? (Object.fromEntries(data.map(({ role, permissions }) => [role, permissions])) as RoleDefaults)
    : undefined
}

export function useRefreshTeam() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: getTeamMembershipsListQueryKey() })
}
