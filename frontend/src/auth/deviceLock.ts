import { useSyncExternalStore } from 'react'

/**
 * The client holds the salon's device: the server answers 423 to everything except her form
 * (ADR 014). The first such answer locks every open tab, so none keeps the salon's data on screen.
 */
let locked = false
const listeners = new Set<() => void>()
const tabs = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('device-lock')

function setLocked() {
  if (locked) return
  locked = true
  listeners.forEach((listener) => listener())
}

tabs?.addEventListener('message', setLocked)

export function lockDevice() {
  if (locked) return
  setLocked()
  tabs?.postMessage('locked')
}

/** There is no way back in the page itself: after unlocking the app loads again. */
export function useDeviceLocked(): boolean {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    () => locked,
  )
}
