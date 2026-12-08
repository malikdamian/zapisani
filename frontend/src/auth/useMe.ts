import { useAuthMeRetrieve } from '../api/generated/auth/auth'
import type { Me } from '../api/generated/model'

/** The logged-in person. A 403 answer means nobody is logged in (or the account is inactive). */
export function useMe() {
  return useAuthMeRetrieve({
    query: { retry: false, staleTime: 5 * 60 * 1000, meta: { errorHandledInline: true } },
  })
}

/** The logged-in person inside pages wrapped in <RequireAuth>. */
export function useCurrentUser(): Me {
  const { data } = useMe()
  if (!data) throw new Error('useCurrentUser() needs <RequireAuth> above it.')
  return data
}
