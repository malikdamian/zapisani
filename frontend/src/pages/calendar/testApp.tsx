import { MantineProvider } from '@mantine/core'
import { Notifications } from '@mantine/notifications'
import { QueryClientProvider } from '@tanstack/react-query'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { RouterProvider } from 'react-router/dom'
import { afterEach, beforeEach, expect, vi } from 'vitest'

import type { Booking, Me, ScheduleCalendar, StaffMember } from '../../api/generated/model'
import { queryClient } from '../../api/queryClient'
import { router } from '../../router'

/** The whole app with a pretended API, for tests of the calendar. */

export const ania: StaffMember = {
  id: 5,
  first_name: 'Ania',
  last_name: 'Nowak',
  position: 0,
  photo_version: '',
}
export const schedule: ScheduleCalendar = {
  days: [],
  shifts: [],
  absences: [],
  blocks: [],
  changed_blocks: [],
}

export const member = (values: Partial<Me> = {}): Me => ({
  id: 1,
  email: 'ania@example.com',
  first_name: 'Ania',
  last_name: 'Nowak',
  role: 'staff',
  permissions: [],
  tenant: { id: 1, name: 'Salon', slug: 'salon' },
  staff_member: 5,
  ...values,
})

/** A visit on 2026-12-28 at 10:00. The API sends an empty reason unless it is cancelled. */
export const visit: Omit<Booking, 'cancel_reason'> & { cancel_reason: '' } = {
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

export const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

let root: Root | undefined

/** `answer` gets the path of each request; what it does not answer is refused with 403. Returns
 * the refused paths of the running test. */
export function setUpApp(answer: (path: string, options?: RequestInit) => Response | undefined) {
  const refused: string[] = []
  beforeEach(() => {
    refused.length = 0
    vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
    vi.stubGlobal('fetch', (url: string, options?: RequestInit) => {
      const { pathname } = new URL(url, 'http://localhost')
      const response = answer(pathname, options)
      if (response) return Promise.resolve(response)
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
    act(() => root?.unmount())
    root = undefined
    queryClient.clear()
    localStorage.clear()
    document.body.innerHTML = ''
    vi.unstubAllGlobals()
  })
  return refused
}

/** Opens `path` in a window of `width` pixels. */
export async function openApp(path: string, width = 1440) {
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
    await router.navigate(path)
    root?.render(
      <MantineProvider env="test">
        <Notifications />
        <QueryClientProvider client={queryClient}>
          <RouterProvider router={router} />
        </QueryClientProvider>
      </MantineProvider>,
    )
  })
}

/** React draws when `act` ends, so the check waits outside it. */
export const until = (check: () => void) =>
  vi.waitFor(
    async () => {
      await act(() => new Promise((resolve) => setTimeout(resolve, 10)))
      check()
    },
    { timeout: 4000 },
  )
export const shows = (text: string) =>
  until(() => expect(document.body.textContent).toContain(text))

/** Clicks what has this text or label. */
export const press = (label: string) =>
  act(async () => {
    const found = [...document.querySelectorAll<HTMLElement>('button, a')].find(
      (element) => element.textContent === label || element.ariaLabel === label,
    )
    if (!found) throw new Error(`Nothing to press: "${label}"`)
    found.click()
    await Promise.resolve()
  })
