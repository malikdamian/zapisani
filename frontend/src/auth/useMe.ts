import { useOutletContext } from 'react-router'

import { useAuthMeRetrieve } from '../api/generated/auth/auth'
import type { Me } from '../api/generated/model'

/** The logged-in person. A 403 answer means nobody is logged in (or the account is inactive). */
export function useMe() {
  return useAuthMeRetrieve({ query: { retry: false, staleTime: 5 * 60 * 1000 } })
}

/** The logged-in person inside pages wrapped in <RequireAuth>. */
export function useCurrentUser(): Me {
  return useOutletContext<Me>()
}
