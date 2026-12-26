// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest'

import type { Booking } from '../../../api/generated/model'
import { router } from '../../../router'
import {
  ania,
  json,
  member,
  openApp,
  press,
  schedule,
  setUpApp,
  shows,
  until,
  visit,
} from '../testApp'

const online = (values: Partial<Booking> = {}) =>
  ({
    ...visit,
    source: 'online',
    status: 'scheduled',
    note: 'Proszę o ciszę',
    is_online_news: true,
    ...values,
  }) as Booking

const api = {
  me: member(),
  visits: [] as Booking[],
  duplicates: [] as unknown[],
  seen: [] as unknown[],
}

setUpApp((path, options) => {
  const news = api.visits.filter((one) => one.is_online_news)
  if (path === '/api/bookings/online-news/seen/') {
    const { bookings } = JSON.parse(String(options?.body)) as {
      bookings: { id: number; version: number }[]
    }
    api.seen.push(bookings)
    api.visits = api.visits.map((one) =>
      bookings.some(({ id, version }) => id === one.id && version === one.version)
        ? { ...one, is_online_news: false }
        : one,
    )
    return new Response(null, { status: 204 })
  }
  const answers: Record<string, unknown> = {
    '/api/auth/me/': api.me,
    '/api/bookings/calendar/': api.visits,
    '/api/bookings/online-news/': news,
    '/api/scheduling/calendar/': schedule,
    '/api/staff/members/': [ania],
    '/api/services/': [],
    '/api/stations/units/': [],
    '/api/services/add-ons/': [],
    '/api/clients/duplicates/': api.duplicates,
  }
  return path in answers ? json(answers[path]) : undefined
})

beforeEach(() => {
  Object.assign(api, {
    me: member({ permissions: ['view_all_bookings'] }),
    visits: [
      online(),
      online({
        id: 43,
        version: 2,
        status: 'cancelled_client',
        cancel_reason: 'client',
        client: 8,
        items: [{ ...visit.items[0], id: 430 }],
        client_info: { id: 8, first_name: 'Iga', last_name: 'Lis', data_removed_at: null },
      }),
    ],
    duplicates: [],
    seen: [],
  })
})

const tab = 'Nowe z internetu (2)'

describe('"Nowe z internetu"', () => {
  it.each([1440, 390])('lists new and cancelled visits at %i px', async (width) => {
    await openApp('/calendar?date=2026-12-28', width)
    await shows(tab)
    await press(tab)
    await shows('Oznacz wszystkie')

    const text = document.body.textContent
    expect(text).toContain('Iga Lis')
    expect(text).toContain('Odwołana')
    expect(text).toContain('Wiadomość: Proszę o ciszę')
    expect(api.seen).toEqual([])
  })

  it('takes everything off the list at once', async () => {
    await openApp('/calendar/online')
    await shows('Ewa Kos')
    await press('Oznacz wszystkie')
    await shows('Nic nowego z internetu.')

    expect(api.seen).toEqual([
      [
        { id: 42, version: 1 },
        { id: 43, version: 2 },
      ],
    ])
  })

  it('opens a visit in the calendar and takes it off', async () => {
    await openApp('/calendar/online')
    await shows('Ewa Kos')
    await press('Pokaż w kalendarzu')
    await until(() => expect(router.state.location.search).toBe('?date=2026-12-28&visit=42'))
    await shows('Nowe z internetu (1)')
    await shows('Umówiona przez internet')
    expect(document.body.textContent).toContain('Wiadomość z rezerwacji')
  })

  it('is taken off by opening the visit in the calendar, too', async () => {
    await openApp('/calendar?date=2026-12-28&visit=42')
    await shows('Nowe z internetu (1)')
    expect(api.seen).toEqual([[{ id: 42, version: 1 }]])
  })

  it('has no tab when nothing is new', async () => {
    api.visits = [online({ is_online_news: false })]
    await openApp('/calendar?date=2026-12-28&visit=42')
    await shows('Umówiona przez internet')
    expect(document.body.textContent).not.toContain('Nowe z internetu')
    expect(api.seen).toEqual([])
  })

  it('leads to the comparison when a new card looks like another one', async () => {
    api.visits = [online({ first_visit: true })]
    api.duplicates = [{ reason: 'same_phone', first: { id: 3 }, second: { id: 7 } }]
    await openApp('/calendar/online')
    await shows('Podobna karta: porównaj')
    const link = [...document.querySelectorAll('a')].find((a) =>
      a.textContent.includes('Podobna karta'),
    )
    expect(link?.getAttribute('href')).toBe('/clients/duplicates?client=7')
  })

  it('is not for a person who sees only their own visits', async () => {
    api.me = member({ permissions: ['manage_own_bookings'] })
    await openApp('/calendar?date=2026-12-28&visit=42')
    await shows('Umówiona przez internet')
    expect(document.body.textContent).not.toContain('Nowe z internetu')
    expect(api.seen).toEqual([])
  })
})
