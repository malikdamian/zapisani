/** Sends one error. By default the SDK also collects clicks, requests, addresses and the console;
 * the app holds health data, so a report is built here from a short list of fields. */
import {
  BrowserClient,
  dedupeIntegration,
  defaultStackParser,
  type ErrorEvent,
  linkedErrorsIntegration,
  makeFetchTransport,
  Scope,
} from '@sentry/browser'

const EMAIL = /[^\s@<>"'(=]+@[^\s@<>"')]+/g
const LONG_NUMBER = /\+?\d(?:[\s-]?\d){6,}/g

const mask = (text = '') => text.replace(EMAIL, '[e-mail]').replace(LONG_NUMBER, '[number]')

function onlySafe(event: ErrorEvent): ErrorEvent {
  return {
    type: undefined,
    event_id: event.event_id,
    timestamp: event.timestamp,
    platform: event.platform,
    level: event.level,
    release: event.release,
    environment: event.environment,
    transaction: event.transaction,
    tags: { app: event.tags?.app },
    exception: {
      values: event.exception?.values?.map(({ type, value, stacktrace }) => ({
        type,
        value: mask(value),
        stacktrace: {
          frames: stacktrace?.frames?.map((frame) => ({
            filename: frame.filename?.replace(/[?#].*/, ''),
            function: frame.function,
            lineno: frame.lineno,
            colno: frame.colno,
            in_app: frame.in_app,
          })),
        },
      })),
    },
  }
}

let client: BrowserClient | undefined

function clientFor(dsn: string): BrowserClient {
  if (client) return client
  client = new BrowserClient({
    dsn,
    release: (import.meta.env.VITE_RELEASE as string | undefined) || undefined,
    environment: 'production',
    transport: makeFetchTransport,
    stackParser: defaultStackParser,
    integrations: [dedupeIntegration(), linkedErrorsIntegration()],
    beforeSend: onlySafe,
    // Also tells Sentry not to keep the IP address of the visitor.
    dataCollection: { userInfo: false, cookies: false, httpHeaders: false, httpBodies: [] },
    sendClientReports: false,
  })
  client.init()
  return client
}

export function send(dsn: string, error: unknown, app: string, page: string): void {
  const scope = new Scope()
  scope.setTag('app', app)
  scope.setTransactionName(page)
  clientFor(dsn).captureException(error, undefined, scope)
}
