// @vitest-environment jsdom
import { act } from 'react'
import { beforeEach, describe, expect, it } from 'vitest'

import type { OnlineVisit } from '../api/generated/model'
import { salonApi } from '../testApi'
import {
  address,
  button,
  click,
  fetchMock,
  json,
  open,
  setUpPage,
  shows,
  text,
  type,
} from '../testPage'
import { setUpTurnstile } from '../testTurnstile'

const NOBODY = { phone: '', first_name: '', last_name: '' }
const NATALIA = { phone: '+48500555123', first_name: 'Natalia', last_name: 'Sowa' }

const visit = (key: string, values: Partial<OnlineVisit> = {}): OnlineVisit => ({
  key,
  starts_at: '2099-01-05T09:15:00Z',
  ends_at: '2099-01-05T10:45:00Z',
  services: [{ id: 1, name: 'Manicure hybrydowy' }],
  people: ['Ania'],
  price: '130.00',
  price_max: null,
  is_cancelled: false,
  cancel_until: '2099-01-04T09:15:00Z',
  ...values,
})
const LATE = visit('2-late', { cancel_until: null })
const EARLIER = visit('3-earlier', {
  starts_at: '2020-01-05T09:15:00Z',
  ends_at: '2020-01-05T10:45:00Z',
  services: [{ id: 3, name: 'Oczyszczanie wodorowe' }],
  cancel_until: null,
})

const api = { me: NOBODY, visits: [] as OnlineVisit[], cancelAnswer: null as Response | null }

setUpPage((url, options) => {
  const key = new Headers(options?.headers).get('Visit-Key')
  const found = api.visits.find((one) => one.key === key)
  if (url.endsWith('/me/')) return json(200, api.me)
  if (url.endsWith('/logout/')) {
    api.me = NOBODY
    return new Response(null, { status: 204 })
  }
  if (url.endsWith('/phone-checks/')) return json(201, { id: 'check', expires_at: '' })
  if (url.endsWith('/confirm/')) {
    api.me = NATALIA
    return json(200, api.me)
  }
  if (url.endsWith('/visits/')) {
    return api.me.phone
      ? json(
          200,
          api.visits.filter((one) => !one.is_cancelled),
        )
      : json(401, { detail: 'Potwierdź numer kodem.', code: 'phone_needed' })
  }
  if (url.endsWith('/bookings/')) {
    return json(409, { detail: 'Masz już wizytę.', code: 'overlapping' })
  }
  if (url.endsWith('/visit/')) {
    return found ? json(200, found) : json(404, { detail: 'Nie działa.', code: 'link_ended' })
  }
  if (url.endsWith('/visit/cancel/')) {
    if (api.cancelAnswer) return api.cancelAnswer
    const cancelled = { ...found!, is_cancelled: true, cancel_until: null }
    api.visits = api.visits.map((one) => (one.key === key ? cancelled : one))
    return json(200, cancelled)
  }
  return salonApi(url)
})
setUpTurnstile()

beforeEach(() => {
  Object.assign(api, { me: NATALIA, visits: [visit('1-abc'), LATE, EARLIER], cancelAnswer: null })
})

const link = (name: string) =>
  [...document.querySelectorAll('a')].find((element) => element.textContent === name)
const follow = (name: string) => act(async () => link(name)?.click())
const cancelRequests = () => fetchMock.mock.calls.filter(([url]) => url.endsWith('/cancel/'))

describe('"Twoje wizyty"', () => {
  it('shows visits ahead and earlier ones', async () => {
    await open('/salon/visits')
    await shows('Wcześniejsze')
    expect(document.querySelectorAll('article')).toHaveLength(3)
    // One can be cancelled online; for the other it is too late.
    expect(
      [...document.querySelectorAll('a')].filter((a) => a.textContent === 'Odwołaj wizytę'),
    ).toHaveLength(1)
    expect(text()).toContain('Żeby odwołać tę wizytę, zadzwoń do salonu.')
    expect(link('Umów ponownie')?.getAttribute('href')).toBe('/salon/time?services=3')
    expect(text()).toContain('+48 500 555 123')
  })

  it('asks for the number and a code on a new phone', async () => {
    api.me = NOBODY
    await open('/salon/visits')
    await shows('Podaj numer')
    await click('Wyślij kod SMS')
    expect(text()).toContain('Numer telefonu ma mieć 9 cyfr.')
    await type('Numer telefonu', '500 555 123')
    await click('Wyślij kod SMS')
    await shows('Kod działa 10 minut')
    await type('Kod', '123456')
    await click('Pokaż wizyty')
    await shows('Wcześniejsze')
  })

  it('logs out', async () => {
    await open('/salon/visits')
    await shows('Wcześniejsze')
    await click('Wyloguj')
    await shows('Ten telefon już Cię nie pamięta.')
    expect(text()).not.toContain('Manicure')
    await open('/salon/visits')
    await shows('Podaj numer')
  })

  it('cancels a visit after one question', async () => {
    await open('/salon/visits')
    await shows('Wcześniejsze')
    await follow('Odwołaj wizytę')
    await shows('Odwołać tę wizytę?')
    expect(cancelRequests()).toHaveLength(0)
    await click('Tak, odwołaj')
    await shows('Zwolniliśmy termin: poniedziałek, 5 stycznia 2099, 10:15.')
    expect(cancelRequests()).toHaveLength(1)
    expect(link('Wybierz inny termin')?.getAttribute('href')).toBe('/salon/time?services=1')
    await follow('Twoje wizyty')
    await shows('Wcześniejsze')
    expect(document.querySelectorAll('article')).toHaveLength(2)
  })

  it('cancels the visit that was in the way of another one', async () => {
    await open('/salon/details?services=1&person=7&week=2027-01-04&day=2027-01-05&time=10:15')
    await shows('Umawiasz się jako')
    await click('Umów wizytę')
    await shows('Masz już wizytę o tej porze.')
    await act(async () => document.querySelector<HTMLElement>('a[aria-label="Wstecz"]')?.click())
    await follow('Twoje wizyty')
    await shows('Wcześniejsze')
    await follow('Odwołaj wizytę')
    await shows('Odwołać tę wizytę?')
    await click('Tak, odwołaj')
    await shows('Zwolniliśmy termin')
    await follow('Wybierz inny termin')
    await shows('Przed południem')
    expect(text()).not.toContain('Masz już wizytę o tej porze.')
  })

  it('keeps the visit when the client changes her mind', async () => {
    await open('/salon/visits')
    await shows('Wcześniejsze')
    await follow('Odwołaj wizytę')
    await shows('Odwołać tę wizytę?')
    await click('Zostaw wizytę')
    await shows('Wcześniejsze')
    expect(address()).toBe('/salon/visits')
    expect(cancelRequests()).toHaveLength(0)
  })
})

describe('the link from an SMS', () => {
  beforeEach(() => {
    api.me = NOBODY
  })

  it('shows the visit without a login and cancels it after a question', async () => {
    await open('/salon/w#1-abc')
    await shows('Manicure hybrydowy')
    await click('Odwołaj wizytę')
    await click('Zostaw wizytę')
    await click('Odwołaj wizytę')
    await click('Tak, odwołaj')
    await shows('Zwolniliśmy termin')
    await open('/salon/w#1-abc')
    await shows('Ta wizyta jest już odwołana')
  })

  it('gives the phone when it is too late', async () => {
    await open('/salon/w#2-late')
    await shows('zadzwoń do salonu')
    expect(() => button('Odwołaj wizytę')).toThrow()
  })

  it('says why the visit was not cancelled', async () => {
    api.cancelAnswer = json(400, { detail: 'Jest już za późno.', code: 'too_late' })
    await open('/salon/w#1-abc')
    await shows('Manicure hybrydowy')
    await click('Odwołaj wizytę')
    await click('Tak, odwołaj')
    await shows('Jest już za późno.')
  })

  it.each(['/salon/w#9-old', '/salon/w'])('that ended offers a new visit: %s', async (ended) => {
    await open(ended)
    await shows('Ten link już nie działa')
    expect(link('Umów nową wizytę')?.getAttribute('href')).toBe('/salon')
  })
})
