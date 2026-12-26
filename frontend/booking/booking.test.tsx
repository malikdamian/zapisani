// @vitest-environment jsdom
import { act } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { BookVisitRequest, OnlineClient } from './api/generated/model'
import { salonApi } from './testApi'
import {
  address,
  button,
  click,
  fetchMock,
  field,
  json,
  open,
  setUpPage,
  shows,
  text,
  type,
} from './testPage'

const NOBODY: OnlineClient = { phone: '', first_name: '', last_name: '' }
const HOUR = 'services=1&person=7&week=2027-01-04&day=2027-01-05&time=10:15'

/** What the API remembers between two visits to the page. */
const api = {
  me: NOBODY,
  booked: [] as BookVisitRequest[],
  refusals: [] as [number, object][],
  codes: 0,
}
const visit = (body: BookVisitRequest) => ({
  key: '5-abc',
  starts_at: body.starts_at,
  ends_at: new Date(Date.parse(body.starts_at) + 90 * 60_000).toISOString(),
  services: [{ id: 1, name: 'Manicure hybrydowy' }],
  people: ['Ania'],
  price: '130.00',
  price_max: null,
  is_cancelled: false,
  cancel_until: '2027-01-04T09:15:00Z',
})

function bookingApi(url: string, options?: RequestInit): Response {
  const body = options?.body ? JSON.parse(String(options.body)) : undefined
  if (url.endsWith('/me/')) return json(200, api.me)
  if (url.endsWith('/logout/')) {
    api.me = NOBODY
    return new Response(null, { status: 204 })
  }
  if (url.endsWith('/phone-checks/')) {
    api.codes += 1
    if (api.refusals.length && api.codes === 1 && 'code' in api.refusals[0][1]) {
      const [status, data] = api.refusals[0]
      if ((data as { code: string }).code === 'daily_limit') return json(status, data)
    }
    return json(201, { id: `check-${api.codes}`, expires_at: '2027-01-01T10:00:00Z' })
  }
  if (url.endsWith('/confirm/')) {
    if (body.code !== '123456') {
      return json(400, { detail: 'To nie jest kod z SMS-a.', code: 'wrong_code' })
    }
    api.me = { ...NOBODY, phone: '+48500555123' }
    return json(200, api.me)
  }
  if (url.endsWith('/bookings/')) {
    api.booked.push(body)
    const refusal = api.refusals.shift()
    if (refusal) return json(...refusal)
    api.me = { ...api.me, first_name: body.first_name, last_name: body.last_name }
    return json(201, visit(body))
  }
  if (url.endsWith('/visit/')) {
    return new Headers(options?.headers).get('Visit-Key') === '5-abc'
      ? json(200, visit(api.booked[0]))
      : json(404, { detail: 'Ten link już nie działa.', code: 'link_ended' })
  }
  return salonApi(url)
}

/** One object for all tests: the page loads Cloudflare's script once. */
const turnstile = {
  fails: false,
  answer: (() => undefined) as () => void,
  render: (
    _box: HTMLElement,
    options: { callback: (token: string) => void; 'error-callback': () => boolean },
  ) => {
    turnstile.answer = () =>
      turnstile.fails ? options['error-callback']() : options.callback(`token-${api.codes + 1}`)
    return 'widget'
  },
  execute: () => turnstile.answer(),
  reset: () => undefined,
  remove: () => undefined,
}

setUpPage(bookingApi)

beforeEach(() => {
  Object.assign(api, { me: NOBODY, booked: [], refusals: [], codes: 0 })
  document.cookie = 'csrftoken=abc'
  turnstile.fails = false
  vi.stubGlobal('turnstile', turnstile)
  // jsdom loads no scripts, so the tag only says that it is ready.
  vi.spyOn(document.head, 'append').mockImplementation((script) => {
    setTimeout(() => (script as HTMLScriptElement).onload?.(new Event('load')))
  })
})
afterEach(() => vi.restoreAllMocks())

const sent = (path: string) =>
  fetchMock.mock.calls
    .filter(([url]) => url.endsWith(path))
    .map(([, options]) => JSON.parse(String(options?.body)))

async function fillIn() {
  await shows('Numer telefonu')
  await type('Imię', 'Natalia')
  await type('Nazwisko', 'Sowa')
  await type('Numer telefonu', '500 555 123')
}
async function enterCode(code = '123456') {
  await shows('Wpisz kod z SMS-a')
  await type('Kod', code)
  await click('Umów wizytę')
}

// First in the file: later the script is there already.
it('loads the person check only on the last steps', async () => {
  await open(`/salon/time?${HOUR}`)
  await shows('Przed południem')
  expect(document.head.append).not.toHaveBeenCalled()
  await click('Dalej')
  await shows('Numer telefonu')
  expect(document.head.append).toHaveBeenCalledOnce()
})

describe('the whole booking', () => {
  it('needs a code the first time and nothing the second time', async () => {
    await open('/salon')
    await shows('Na co chcesz się umówić?')
    await click('Manicure hybrydowy')
    await click('Wybierz termin')
    await shows('Przed południem')
    await click('10:15')
    await click('Dalej')
    await fillIn()
    await click('Dodaj wiadomość dla salonu')
    await type('Wiadomość dla salonu', 'mam starą hybrydę')
    await click('Wyślij kod SMS')
    expect(sent('/phone-checks/')).toEqual([{ phone: '+48500555123', turnstile_token: 'token-1' }])
    expect(text()).toContain('+48 500 555 123')
    await enterCode()
    await shows('Do zobaczenia!')
    expect(sent('/confirm/')).toEqual([{ code: '123456', remember: true }])
    expect(api.booked).toEqual([
      {
        request_key: expect.stringMatching(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab]/),
        services: [1],
        person: null,
        starts_at: '2027-01-05T09:15:00.000Z',
        first_name: 'Natalia',
        last_name: 'Sowa',
        note: 'mam starą hybrydę',
        wants_promotions: false,
      },
    ])
    expect(address()).toBe('/salon/done#5-abc')
    expect(text()).toContain('do 24 godzin przed terminem')

    await open(`/salon/details?${HOUR}`)
    await shows('Umawiasz się jako')
    expect(text()).toContain('Natalia Sowa')
    await click('Umów wizytę')
    await shows('Do zobaczenia!')
    expect(api.codes).toBe(1)
    expect(api.booked[1]).toMatchObject({ first_name: 'Natalia', person: 7 })
    expect(api.booked[1].request_key).not.toBe(api.booked[0].request_key)
  })

  it('shows the visit again after a reload', async () => {
    api.booked = [{ starts_at: '2027-01-05T09:15:00Z' } as BookVisitRequest]
    await open('/salon/done#5-abc')
    await shows('5 stycznia')
    expect(text()).toContain('10:15')
  })
})

describe('the details', () => {
  it('says what is missing and goes to the first such field', async () => {
    await open(`/salon/details?${HOUR}`)
    await shows('Numer telefonu')
    await type('Imię', 'Natalia')
    await type('Numer telefonu', '500 555')
    await click('Wyślij kod SMS')
    expect(text()).toContain('Wpisz nazwisko.')
    expect(text()).toContain('Numer telefonu ma mieć 9 cyfr.')
    expect(text()).not.toContain('Wpisz imię.')
    expect(document.activeElement).toBe(field('Nazwisko'))
    expect(api.codes).toBe(0)
  })

  it('does not tick the consent to promotions', async () => {
    await open(`/salon/details?${HOUR}`)
    await shows('promocje SMS-em')
    expect(field('Chcę dostawać promocje').checked).toBe(false)
  })

  it('forgets the phone of somebody else', async () => {
    api.me = { phone: '+48500555123', first_name: 'Natalia', last_name: 'Sowa' }
    await open(`/salon/details?${HOUR}`)
    await shows('Umawiasz się jako')
    await click('To nie ja, wyloguj')
    await shows('Numer telefonu')
    expect(text()).not.toContain('Natalia')
    expect(api.me).toBe(NOBODY)
  })
})

describe('the code', () => {
  it('can be typed again after a mistake', async () => {
    await open(`/salon/details?${HOUR}`)
    await fillIn()
    await click('Wyślij kod SMS')
    await enterCode('111111')
    await shows('To nie jest kod z SMS-a.')
    expect(api.booked).toHaveLength(0)
    await enterCode()
    await shows('Do zobaczenia!')
  })

  it('can be sent again after a minute', async () => {
    await open(`/salon/details?${HOUR}`)
    await fillIn()
    await click('Wyślij kod SMS')
    await shows('Wpisz kod z SMS-a')
    expect(button('Wyślij kod jeszcze raz (za').disabled).toBe(true)
    const now = Date.now()
    vi.spyOn(Date, 'now').mockReturnValue(now + 61_000)
    await vi.waitFor(async () => {
      await act(async () => await new Promise((done) => setTimeout(done, 100)))
      expect(button('Wyślij kod jeszcze raz').disabled).toBe(false)
    }, 3000)
    await click('Wyślij kod jeszcze raz')
    await shows('Wysłaliśmy nowy kod.')
    expect(sent('/phone-checks/')[1].turnstile_token).toBe('token-2')
  })

  it('is not asked for again when only the booking failed', async () => {
    api.refusals = [[500, {}]]
    await open(`/salon/details?${HOUR}`)
    await fillIn()
    await click('Wyślij kod SMS')
    await enterCode()
    await shows('Coś poszło nie tak.')
    await click('Umów wizytę')
    await shows('Do zobaczenia!')
    expect(sent('/confirm/')).toHaveLength(1)
    // The same key: if the first request did book, there is still one visit.
    expect(api.booked[1].request_key).toBe(api.booked[0].request_key)
  })
})

describe('a refused booking', () => {
  it('goes back to the hours when somebody took this one, and keeps the typed data', async () => {
    api.refusals = [[409, { detail: 'Zajęte.', code: 'taken' }]]
    await open(`/salon/details?${HOUR}`)
    await fillIn()
    await click('Wyślij kod SMS')
    await enterCode()
    await shows('Ktoś właśnie zajął 10:15.')
    await shows('Po południu')
    expect(button('Wybierz godzinę').disabled).toBe(true)
    await click('15:00')
    expect(text()).not.toContain('Ktoś właśnie zajął')
    await click('Dalej')
    await shows('Potwierdzony numer telefonu')
    expect(field('Imię').value).toBe('Natalia')
    await click('Umów wizytę')
    await shows('Do zobaczenia!')
    expect(api.codes).toBe(1)
    expect(api.booked[1].request_key).not.toBe(api.booked[0].request_key)
  })

  it.each([
    [403, 'blocked', 'Nie możemy zapisać tej wizyty przez internet.'],
    [400, 'too_many_visits', 'Masz już najwięcej wizyt.'],
    [400, 'same_service', 'Masz już najwięcej wizyt.'],
  ])('asks to call: %i %s', async (status, code, message) => {
    api.me = { phone: '+48500555123', first_name: 'Natalia', last_name: 'Sowa' }
    api.refusals = [[status, { detail: 'Masz już najwięcej wizyt.', code }]]
    await open(`/salon/details?${HOUR}`)
    await shows('Umawiasz się jako')
    await click('Umów wizytę')
    await shows('Umów tę wizytę telefonicznie')
    expect(text()).toContain(message)
    expect(text()).toContain('pn–pt 8:00–19:00, so 9:00–15:00')
    expect(document.querySelector('a[href="tel:225550123"]')).not.toBeNull()
  })

  it('asks to call when no more codes can be sent today', async () => {
    api.refusals = [[429, { detail: 'Nie możemy teraz wysłać kodu.', code: 'daily_limit' }]]
    await open(`/salon/details?${HOUR}`)
    await fillIn()
    await click('Wyślij kod SMS')
    await shows('Umów tę wizytę telefonicznie')
    expect(text()).toContain('Nie możemy teraz wysłać kodu.')
  })

  it('asks for the phone again when the browser is no longer remembered', async () => {
    api.me = { phone: '+48500555123', first_name: 'Natalia', last_name: 'Sowa' }
    api.refusals = [[401, { detail: 'Potwierdź numer kodem.', code: 'phone_needed' }]]
    await open(`/salon/details?${HOUR}`)
    await shows('Umawiasz się jako')
    await click('Umów wizytę')
    await shows('Potwierdź numer kodem.')
    expect(button('Wyślij kod SMS')).toBeDefined()
  })
})

describe('the person check', () => {
  it('that fails can be tried again', async () => {
    turnstile.fails = true
    await open(`/salon/details?${HOUR}`)
    await fillIn()
    await click('Wyślij kod SMS')
    await shows('Nie udało się sprawdzić, że nie jesteś robotem.')
    expect(api.codes).toBe(0)
    turnstile.fails = false
    await click('Wyślij kod SMS')
    await shows('Wpisz kod z SMS-a')
  })
})
