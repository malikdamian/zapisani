import type { ReactNode } from 'react'

import type { PermissionEnum } from '../api/generated/model'
import { hasAnyPermission } from '../layout/modules'
import { ForbiddenPage } from '../pages/ForbiddenPage'
import { useCurrentUser } from './useMe'

type Props = { anyOf?: PermissionEnum[]; children: ReactNode }

/** Hiding a menu item is not enough: a page opened by its address is checked here too. */
export function RequirePermission({ anyOf, children }: Props) {
  const me = useCurrentUser()
  return hasAnyPermission(me.permissions, anyOf) ? children : <ForbiddenPage />
}
