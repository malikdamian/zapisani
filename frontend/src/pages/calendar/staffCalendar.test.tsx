// @vitest-environment jsdom
import { MantineProvider } from '@mantine/core'
import { Notifications } from '@mantine/notifications'
import { QueryClientProvider } from '@tanstack/react-query'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { RouterProvider } from 'react-router/dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Booking, Me, ScheduleCalendar, StaffMember } from '../../api/generated/model'
import { queryClient } from '../../api/queryClient'
import i18n from '../../i18n'
import { router } from '../../router'

const me: Me = {
  id: 1,
  email: 'ania@example.com',
  first_name: 'Ania',
  last_name: 'Nowak',
  role: 'staff',
  permissions: [],
  tenant: { id: 1, name: 'Salon', slug: 'salon' },
  staff_member: 5,
}
const ania: StaffMember = { id: 5, first_name: 'Ania', last_name: 'Nowak', position: 0 }
const schedule: ScheduleCalendar = {
  days: [],
  shifts: [],
  absences: [],
  blocks: [],
  changed_blocks: [],
}
/** The API sends an empty reason for a visit that is not cancelled. */
const visit: Omit<Booking, 'cancel_reason'> & { cancel_reason: '' } = {
  id: 42,
  client: 7,
  client_info: { id: 7, first_name: 'Ewa', last_name: 'Kos', data_removed_at: null },
  status: 'confirmed',
  cancel_reason: '',
  cancel_note: '',
  status_changed_at: null,
  status_changed_by: null,
  note: '',
  source: 'staff',
  created_by: null,
  created_at: '2026-12-20T09:00:00Z',
  updated_at: '2026-12-20T09:00:00Z',
  version: 1,
  overridden_rules: [],
  items: [
    {
      id: 420,
      position: 0,
      service: 3,
      service_name: 'Peeling',
      staff_member: 5,
      resource: null,
      starts_at: '2026-12-28T09:00:00Z',
      ends_at: '2026-12-28T10:00:00Z',
      duration_minutes: 60,
      price: null,
      price_max: null,
      add_ons: [{ id: 9, add_on: 2, name: 'Lampa LED', price: null, extra_minutes: 0 }],
    },
  ],
  sale: null,
  first_visit: false,
  no_show_packages: [],
  suggested_return: null,
  form_state: null,
  is_online_news: false,
}

/** What the API lets a person without any permission read; it answers 403 to the rest. */
const READABLE: Record<string, unknown> = {
  '/api/auth/me/': me,
  '/api/bookings/calendar/': [visit],
  '/api/scheduling/calendar/': schedule,
  '/api/staff/members/': [ania],
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

let root: Root
let refused: string[]

beforeEach(() => {
  refused = []
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('fetch', (url: string) => {
    const { pathname } = new URL(url, 'http://localhost')
    if (pathname in READABLE) return Promise.resolve(json(READABLE[pathname]))
    refused.push(pathname)
    return Promise.resolve(json({ detail: 'Nie masz uprawnień.' }, 403))
  })
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  )
})

afterEach(() => {
  act(() => root.unmount())
  queryClient.clear()
  localStorage.clear()
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
})

/** The whole app at `width` pixels, on the day of the visit and with the visit open. */
async function openCalendar(width: number) {
  vi.stubGlobal('matchMedia', (query: string) => {
    const [, side, em] = /(min|max)-width: ([\d.]+)em/.exec(query) ?? []
    const edge = Number(em) * 16
    return {
      matches: side === 'min' ? width >= edge : side === 'max' ? width <= edge : false,
      media: query,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }
  })
  root = createRoot(document.body.appendChild(document.createElement('div')))
  await act(async () => {
    await router.navigate('/calendar?date=2026-12-28&visit=42')
    root.render(
      <MantineProvider env="test">
        <Notifications />
        <QueryClientProvider client={queryClient}>
          <RouterProvider router={router} />
        </QueryClientProvider>
      </MantineProvider>,
    )
  })
  await act(() => vi.waitFor(() => expect(document.body.textContent).toContain('+ Lampa LED')))
}

const press = (label: string) =>
  act(async () => {
    const button = document.querySelector<HTMLElement>(`[aria-label="${label}"]`)
    if (!button) throw new Error(`No button "${label}"`)
    button.click()
    await Promise.resolve()
  })

describe('the address of the calendar', () => {
  it('follows the day and drops the visit of the day before', async () => {
    await openCalendar(1440)
    const steps = history.length
    await press(i18n.t('calendar.nextDay'))

    expect(router.state.location.search).toBe('?date=2026-12-29')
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
