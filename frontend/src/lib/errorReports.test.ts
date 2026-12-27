// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { pageOf } from './errorReports'

const fetchMock = vi.fn<(url: string, options: RequestInit) => Promise<Response>>()
let reports: typeof import('./errorReports')

beforeEach(async () => {
  vi.resetModules()
  vi.stubEnv('VITE_SENTRY_DSN', 'https://key@o1.ingest.de.sentry.io/2')
  vi.stubEnv('VITE_RELEASE', 'abc123')
  vi.stubGlobal('fetch', fetchMock)
  fetchMock.mockReset().mockImplementation(async () => new Response('{}'))
  window.history.replaceState(null, '', '/clients/1706/visits?q=Kowalska#tajne')
  document.cookie = 'csrftoken=tajne'
  reports = await import('./errorReports')
})

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

const bodies = () => fetchMock.mock.calls.map(([, options]) => String(options.body))
const sent = (count = 1) => vi.waitFor(() => expect(bodies()).toHaveLength(count))
const nothing = async () => {
  await new Promise((done) => setTimeout(done, 200))
  expect(bodies()).toEqual([])
}

test('a report has the error, the page and the version, and nothing about a person', async () => {
  reports.watchErrors('staff')
  document.body.innerHTML = '<button>Ewa Kowalska</button>'
  document.querySelector('button')!.click()
  console.log('Ewa Kowalska')

  reports.reportError(new TypeError('No route to 512 000 111, ewa@example.com'))
  await sent()

  const [header, , event] = bodies()[0]
    .split('\n')
    .map((line) => JSON.parse(line))
  expect(fetchMock.mock.calls[0][0]).toContain('https://o1.ingest.de.sentry.io/api/2/')
  expect(event.exception.values[0]).toMatchObject({
    type: 'TypeError',
    value: 'No route to [number], [e-mail]',
  })
  expect(event.exception.values[0].stacktrace.frames.length).toBeGreaterThan(0)
  expect(event).toMatchObject({
    release: 'abc123',
    tags: { app: 'staff' },
    transaction: '/clients/:id/visits',
  })
  expect(event.sdk?.settings?.infer_ip).toBe('never')
  for (const field of ['request', 'user', 'breadcrumbs', 'extra']) {
    expect(event).not.toHaveProperty(field)
  }
  expect(JSON.stringify([header, event])).not.toMatch(/Kowalska|tajne|1706|512|ewa@/)
})

test('errors nobody caught are reported', async () => {
  reports.watchErrors('booking')

  window.dispatchEvent(new ErrorEvent('error', { error: new Error('one') }))
  await sent(1)
  window.dispatchEvent(
    Object.assign(new Event('unhandledrejection'), { reason: new Error('two') }) as Event,
  )
  await sent(2)
})

test('an answer of the API is not reported', async () => {
  // The same copy of the class as in the module under test.
  const { ApiError } = await import('../api/http')
  reports.reportError(new ApiError(500, {}))
  await nothing()
})

test.each([
  ['a lost connection', () => new TypeError('Failed to fetch')],
  [
    'an extension of the browser',
    () => Object.assign(new Error('x'), { stack: 'at chrome-extension://abc/a.js:1:1' }),
  ],
])('%s is not reported', async (_name, error) => {
  reports.reportError(error())
  await nothing()
})

test('without an address nothing is sent', async () => {
  vi.stubEnv('VITE_SENTRY_DSN', '')
  reports.reportError(new Error('x'))
  await nothing()
})

test('a page that breaks again and again stops reporting', async () => {
  for (let number = 0; number < 15; number += 1) reports.reportError(new Error(`error ${number}`))
  await sent(10)
})

test('ids are not in the page', () => {
  expect(pageOf('/clients/12/visits')).toBe('/clients/:id/visits')
  expect(pageOf('/am-salon/time')).toBe('/am-salon/time')
})
