import { Navigate, Outlet, useSearchParams } from 'react-router'

import { FullPageLoader } from '../components/FullPageLoader'
import { safeNextPath } from './safeNextPath'
import { useMe } from './useMe'

export function GuestOnly() {
  const [searchParams] = useSearchParams()
  const me = useMe()

  if (me.isPending) return <FullPageLoader />
  if (me.data) return <Navigate to={safeNextPath(searchParams.get('next'))} replace />
  return <Outlet />
}
