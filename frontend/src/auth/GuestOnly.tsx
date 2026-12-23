import { Navigate, Outlet, useSearchParams } from 'react-router'

import { FullPageLoader } from '../components/FullPageLoader'
import { safeNextPath } from './safeNextPath'
import { useMe } from './useMe'

export function GuestOnly() {
  const [searchParams] = useSearchParams()
  const me = useMe()

  // isFetched, not isPending: without data every refetch (e.g. on window focus) is pending again,
  // and the loader would take away a half-filled login form.
  if (!me.isFetched) return <FullPageLoader />
  // isSuccess, not data: after a failed refetch the old data is still there.
  if (me.isSuccess) return <Navigate to={safeNextPath(searchParams.get('next'))} replace />
  return <Outlet />
}
