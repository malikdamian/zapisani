// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'

import i18n from '../../i18n'
import { router } from '../../router'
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
} from './testApp'

/** What the API lets a person without any permission read; it answers 403 to the rest. */
const READABLE: Record<string, unknown> = {
  '/api/auth/me/': member(),
  '/api/bookings/calendar/': [visit],
  '/api/scheduling/calendar/': schedule,
  '/api/staff/members/': [ania],
}

const refused = setUpApp((path) => (path in READABLE ? json(READABLE[path]) : undefined))

/** The day of the visit, with the visit open. */
async function openCalendar(width: number) {
  await openApp('/calendar?date=2026-12-28&visit=42', width)
  await shows('+ Lampa LED')
}

describe('the address of the calendar', () => {
  it('follows the day and drops the visit of the day before', async () => {
    await openCalendar(1440)
    const steps = history.length
    await press(i18n.t('calendar.nextDay'))

    await until(() => expect(router.state.location.search).toBe('?date=2026-12-29'))
    expect(history.length).toBe(steps)
  })

  it('shows a linked visit also when the month view was used last', async () => {
    localStorage.setItem('zapisani.calendar.1', JSON.stringify({ view: 'month', version: 3 }))
    await openCalendar(1440)

    expect(document.body.textContent).toContain('Ewa Kos')
    expect(document.querySelector('.rbc-time-view')).not.toBeNull()
  })
})

describe('the calendar of a person who only sees their own', () => {
  it.each([1440, 390])('opens with a visit and no refused request at %i px', async (width) => {
    await openCalendar(width)

    expect(refused).toEqual([])
    expect(document.body.textContent).not.toContain(i18n.t('errors.title'))
    expect(document.body.textContent).toContain('Ewa Kos')
    expect(document.body.textContent).not.toContain('zł')
  })
})
