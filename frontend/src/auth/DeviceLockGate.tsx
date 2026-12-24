import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { lazy, type ReactNode, Suspense, useEffect } from 'react'

import { getSigningCurrentQueryKey } from '../api/generated/signing/signing'
import { FullPageLoader } from '../components/FullPageLoader'
import { useDeviceLocked } from './deviceLock'

const SigningPage = lazy(async () => ({
  default: (await import('../pages/signing/SigningPage')).SigningPage,
}))

/** While the device is locked, the client's form takes the place of the whole app, so neither
 * "back" nor another address leads anywhere else. */
export function DeviceLockGate({ children }: { children: ReactNode }) {
  const locked = useDeviceLocked()
  const queryClient = useQueryClient()

  useEffect(() => {
    if (!locked) return
    // Clients and visits loaded before must not stay in the memory of a device she holds.
    const [form] = getSigningCurrentQueryKey()
    queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== form })
    notifications.clean()
  }, [locked, queryClient])

  if (!locked) return children
  return (
    <Suspense fallback={<FullPageLoader />}>
      <SigningPage />
    </Suspense>
  )
}
