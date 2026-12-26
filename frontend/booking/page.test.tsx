// @vitest-environment jsdom
import './i18n'

import { QueryClientProvider } from '@tanstack/react-query'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { createMemoryRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { queryClient } from './api/queryClient'
import { routes } from './router'
import { makeSalon } from './testSalon'

const DAYS: Record<string, string[]> = {
  '2027-01-05': ['2027-01-05T09:15:00Z', '2027-01-05T14:00:00Z'],
  '2027-01-07': ['2027-01-07T17:00:00Z'],
}

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })

/** Free on Tuesday 5 and Thursday 7 January; Kasia (8) has nothing. */
function answer(url: string): Response {
  const { pathname, searchParams } = new URL(url, 'http://localhost')
  if (pathname.endsWith('/info/')) return json(200, makeSalon())
  const from = searchParams.get('date') ?? '2027-01-01'
  const free = searchParams.get('person') === '8' ? {} : DAYS
  const days = Array.from({ length: Number(searchParams.get('days')) }, (_, number) => {
    const date = new Date(Date.parse(from) + number * 86_400_000).toISOString().slice(0, 10)
    return { date, times: (free as typeof DAYS)[date] ?? [] }
  })
  return json(200, {
    first_date: '2027-01-01',
    last_date: '2027-02-01',
    days,
    people: [
      { id: 7, first_day: '2027-01-05' },
      { id: 8, first_day: null },
    ],
  })
}

const fetchMock = vi.fn(async (url: string) => answer(url))
let root: Root
let router: ReturnType<typeof createMemoryRouter>

async function open(address: string) {
  router = createMemoryRouter(routes, { initialEntries: [address] })
  await act(async () =>
    root.render(
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    ),
  )
}
/** What a screen reader gets, without the styles that Mantine puts in the page. */
const textOf = (element: Element) => {
  const copy = element.cloneNode(true) as Element
  copy.querySelectorAll('style, [aria-hidden="true"]').forEach((hidden) => hidden.remove())
  return copy.textContent ?? ''
}
const text = () => textOf(document.body)
const settle = () => act(async () => await new Promise((done) => setTimeout(done, 10)))
// The check stays outside act(): an error inside it would drop React's waiting work.
const shows = (part: string, timeout = 1000) =>
  vi.waitFor(async () => {
    await settle()
    expect(text()).toContain(part)
  }, timeout)
const buttons = () => [...document.querySelectorAll('button')]
const button = (name: string) => {
  const found = buttons().find((element) =>
    (element.getAttribute('aria-label') ?? textOf(element)).startsWith(name),
  )
  if (!found) throw new Error(`No button "${name}"`)
  return found
}
const click = (name: string) => act(async () => button(name).click())
const address = () => router.state.location.pathname + router.state.location.search

beforeEach(() => {
  queryClient.clear()
  fetchMock.mockReset().mockImplementation(async (url) => answer(url))
  vi.stubGlobal('fetch', fetchMock)
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('scrollTo', vi.fn())
  vi.stubGlobal('matchMedia', () => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }))
  root = createRoot(document.body.appendChild(document.createElement('div')))
})

afterEach(() => {
  act(() => root.unmount())
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
})

describe('the booking page', () => {
  it('leads from the services to a free hour', async () => {
    await open('/salon')
    await shows('Na co chcesz się umówić?')
    await click('Manicure hybrydowy')
    expect(button('Oczyszczanie').disabled).toBe(true)
    expect(button('Oczyszczanie').textContent).toContain('umów osobno')
    await click('Pedicure hybrydowy')
    expect(text()).toContain('2 godz. 45 min'.replaceAll(' ', '\u00a0').replace('.\u00a0', '. '))

    await click('Wybierz termin')
    await shows('Przed południem')
    // Only Ania does both, so there is nobody to choose.
    expect(document.querySelector('[aria-label="Osoba"]')).toBeNull()
    expect(button('Wtorek, 5 stycznia').getAttribute('aria-pressed')).toBe('true')
    expect(button('Środa, 6 stycznia').disabled).toBe(true)
    expect(button('Wybierz godzinę').disabled).toBe(true)

    await click('10:15')
    await click('Dalej')
    expect(address()).toBe(
      '/salon/details?services=1%2C2&week=2027-01-04&day=2027-01-05&time=10%3A15',
    )
    expect(text()).toContain('Ania')
  })

  it('opens again with the same choice and goes back to the services', async () => {
    await open('/salon/time?services=1&person=7&day=2027-01-07&time=18:00')
    await shows('Wieczorem')
    expect(button('18:00').getAttribute('aria-pressed')).toBe('true')
    expect(button('Ania').getAttribute('aria-pressed')).toBe('true')
    await act(async () => document.querySelector<HTMLElement>('[aria-label="Wstecz"]')?.click())
    expect(button('Manicure').getAttribute('aria-pressed')).toBe('true')
  })

  it('does not go on with an hour that is no longer free', async () => {
    await open('/salon/time?services=1&day=2027-01-05&time=9:00')
    await shows('Przed południem')
    expect(button('Wybierz godzinę').disabled).toBe(true)
    expect(text()).not.toContain('5 stycznia, 9:00')
  })

  it('says that a person has no free hours and gives the phone', async () => {
    await open('/salon/time?services=1&person=8')
    await shows('Przez internet nie ma teraz wolnych godzin.')
    expect(document.querySelector('a[href="tel:225550123"]')).not.toBeNull()
  })

  it('shows the nearest free day from a week without hours', async () => {
    await open('/salon/time?services=1&week=2027-01-11')
    await shows('W tym tygodniu nie ma wolnych godzin.')
    await click('Pokaż najbliższy wolny dzień: wt 5.01')
    await shows('Przed południem')
  })

  it('needs a service before the time and a time before the details', async () => {
    await open('/salon/time')
    await shows('Na co chcesz się umówić?')
    await open('/salon/details?services=1')
    await shows('Kiedy i u kogo?')
  })

  it('says that the page is off', async () => {
    fetchMock.mockImplementation(async () => json(404, { detail: 'Not found.' }))
    await open('/other')
    await shows('Ta strona rezerwacji nie działa')
    expect(buttons()).toHaveLength(0)
  })

  it('can be tried again after a lost connection', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'))
    await open('/salon')
    // After the retries, 1 and 2 seconds later.
    await shows('Sprawdź połączenie', 5000)
    fetchMock.mockImplementation(async (url) => answer(url))
    await click('Spróbuj jeszcze raz')
    await shows('Na co chcesz się umówić?')
  })

  it('loads the offer again when a chosen service is gone', async () => {
    await open('/salon')
    await shows('Na co chcesz się umówić?')
    await click('Manicure hybrydowy')
    fetchMock.mockImplementation(async (url) =>
      url.includes('/times/')
        ? json(400, { services: ['Wybierz usługi jeszcze raz.'] })
        : json(200, makeSalon({ categories: makeSalon().categories.slice(1) })),
    )
    await click('Wybierz termin')
    await shows('Oferta salonu właśnie się zmieniła')
    await click('Odśwież')
    await shows('Na co chcesz się umówić?')
    expect(text()).not.toContain('Manicure')
  })
})
