/** Errors of the staff app and the booking page, for Sentry. The library is loaded only when
 * something breaks, so nobody downloads it on a normal day. */
import { ApiError } from '../api/http'

const REPORTS_PER_VISIT = 10

let app = ''
let sent = 0

/** Not bugs of the page: the backend reports its own errors, the rest is the network or an
 * extension of the browser. */
function isExpected(error: unknown): boolean {
  if (error instanceof ApiError) return true
  if (!(error instanceof Error)) return false
  return (
    error.name === 'AbortError' ||
    /^(Failed to fetch|Load failed|NetworkError)/.test(error.message) ||
    /-extension:\/\//.test(error.stack ?? '')
  )
}

/** The address without ids. What comes after "?" and "#" can open a form or a visit. */
export const pageOf = (path: string) => path.replace(/[^/]*\d[^/]*/g, ':id')

export function reportError(error: unknown): void {
  const dsn = import.meta.env.VITE_SENTRY_DSN as string | undefined
  if (!dsn || isExpected(error) || sent >= REPORTS_PER_VISIT) return
  sent += 1
  const page = pageOf(window.location.pathname)
  import('./sentry').then(
    ({ send }) => send(dsn, error, app, page),
    () => undefined,
  )
}

/** Also the errors that React does not catch: it passes them on to the window. */
export function watchErrors(name: 'staff' | 'booking'): void {
  app = name
  window.addEventListener('error', (event) => {
    // Without the error it is a script of another site, or a harmless notice of the browser.
    if (event.error) reportError(event.error)
  })
  window.addEventListener('unhandledrejection', (event) => reportError(event.reason))
}
