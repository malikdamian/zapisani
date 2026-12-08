import type { ReactNode } from 'react'

import type { PermissionEnum } from '../api/generated/model'
import { hasAllPermissions, hasAnyPermission } from '../layout/modules'
import { ForbiddenPage } from '../pages/ForbiddenPage'
import { useCurrentUser } from './useMe'

type Props = { anyOf?: PermissionEnum[]; allOf?: PermissionEnum[]; children: ReactNode }

/** Hiding a menu item is not enough: a page opened by its address is checked here too. */
export function RequirePermission({ anyOf, allOf, children }: Props) {
  const me = useCurrentUser()
  const allowed =
    hasAnyPermission(me.permissions, anyOf) && hasAllPermissions(me.permissions, allOf)
  return allowed ? children : <ForbiddenPage />
}
