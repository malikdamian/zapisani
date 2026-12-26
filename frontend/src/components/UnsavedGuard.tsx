import { useEffect } from 'react'
import { useBlocker } from 'react-router'

import { UnsavedDialog } from './UnsavedDialog'

type Props = {
  when: boolean
  /** Also when only the part after "?" changes, for pages that keep the chosen item there. */
  search?: boolean
}

/** Asks before leaving a page with unsaved changes, in the app and when the tab is closed. */
export function UnsavedGuard({ when, search = false }: Props) {
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      when &&
      (currentLocation.pathname !== nextLocation.pathname ||
        (search && currentLocation.search !== nextLocation.search)),
  )

  useEffect(() => {
    if (!when) return
    // The browser shows its own question; the app cannot change its text.
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [when])

  return (
    <UnsavedDialog
      opened={blocker.state === 'blocked'}
      onStay={() => blocker.reset?.()}
      onLeave={() => blocker.proceed?.()}
    />
  )
}
