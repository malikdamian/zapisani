// @vitest-environment jsdom
import { act } from 'react'
import { describe, expect, it } from 'vitest'

import texts from './locales/pl.json'
import { salonApi } from './testApi'
import {
  address,
  answerWith,
  button,
  buttons,
  click,
  fetchMock,
  json,
  open,
  setUpPage,
  shows,
  text,
} from './testPage'
import { makeSalon } from './testSalon'

setUpPage(salonApi)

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

  it('shows the photo of a person, and the initial without one or when it is gone', async () => {
    const people = makeSalon().people.map((person) =>
      person.name === 'Ania' ? { ...person, photo_version: 'abc' } : person,
    )
    answerWith((url) => (url.endsWith('/info/') ? json(200, makeSalon({ people })) : salonApi(url)))
    await open('/salon/time?services=1')
    await shows('Przed południem')
    const photos = () => [...document.querySelectorAll('img')]
    expect(photos().map((photo) => photo.getAttribute('src'))).toEqual([
      '/api/public/salon/people/7/photo/?v=abc',
    ])
    expect(button('Kasia').textContent).toMatch(/^KKasia/)

    await act(async () => photos()[0]?.dispatchEvent(new Event('error')))
    expect(photos()).toEqual([])
    expect(button('Ania').textContent).toMatch(/^AAnia/)
  })

  it('does not go on with an hour that is no longer free', async () => {
    await open('/salon/time?services=1&day=2027-01-05&time=9:00')
    await shows('Przed południem')
    expect(button('Wybierz godzinę').disabled).toBe(true)
    expect(text()).not.toContain('5 stycznia, 9:00')
  })

  it('says that a person has no free hours and gives the phone', async () => {
    await open('/salon/time?services=1&person=8')
    await shows('Nie ma teraz wolnych godzin.')
    expect(document.querySelector('a[href="tel:225550123"]')).not.toBeNull()
  })

  it('shows the nearest free day from a week without hours', async () => {
    await open('/salon/time?services=1&week=2027-01-11')
    await shows('W tym tygodniu nie ma wolnych godzin.')
    await click('Pokaż najbliższy wolny dzień: wt 5.01')
    await shows('Przed południem')
  })

  it('does not say that booking online is online', () => {
    expect(JSON.stringify(texts)).not.toMatch(/przez internet/i)
  })

  it('needs a service before the time and a time before the details', async () => {
    await open('/salon/time')
    await shows('Na co chcesz się umówić?')
    await open('/salon/details?services=1')
    await shows('Kiedy i u kogo?')
  })

  it('says that the page is off', async () => {
    answerWith(() => json(404, { detail: 'Not found.' }))
    await open('/other')
    await shows('Ta strona rezerwacji nie działa')
    expect(buttons()).toHaveLength(0)
  })

  it('can be tried again after a lost connection', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'))
    await open('/salon')
    // After the retries, 1 and 2 seconds later.
    await shows('Sprawdź połączenie', 5000)
    answerWith(salonApi)
    await click('Spróbuj jeszcze raz')
    await shows('Na co chcesz się umówić?')
  })

  it('loads the offer again when a chosen service is gone', async () => {
    await open('/salon')
    await shows('Na co chcesz się umówić?')
    await click('Manicure hybrydowy')
    answerWith((url) =>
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
