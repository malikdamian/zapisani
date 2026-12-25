import { describe, expect, it } from 'vitest'

import type { Booking, BookingSale, Me } from '../../api/generated/model'
import {
  actionLayout,
  cancelStatus,
  mayChange,
  mayClose,
  mayMessage,
  visitActions,
  mayChangePrice,
  visitWhen,
} from './visitActions'

const NOW = new Date('2027-03-15T09:00:00+01:00')
const PAST = '2027-03-14T10:00:00+01:00'

const booking = (
  status: Booking['status'],
  staff = 2,
  start = '2027-03-15T10:00:00+01:00',
  sale: BookingSale | null = null,
) =>
  ({
    id: 1,
    status,
    sale,
    items: [
      {
        staff_member: staff,
        starts_at: start,
        ends_at: '2027-03-15T11:30:00+01:00',
        duration_minutes: 90,
      },
    ],
  }) as unknown as Booking

const me = (permissions: Me['permissions'], staff_member: number | null = 2) =>
  ({ permissions, staff_member }) as Me

const OWNER = me([
  'close_visits',
  'manage_own_bookings',
  'manage_all_bookings',
  'correct_bookings',
  'delete_bookings',
])
const RECEPTION = me(['close_visits', 'manage_own_bookings', 'manage_all_bookings'])
const STAFF = me(['close_visits', 'manage_own_bookings'])
const SALE = {
  id: 9,
  date: '2027-03-15',
  total: '120.00',
  received_by_name: null,
  payments: [],
  items: [],
  add_ons: [],
} as BookingSale

describe('mayChange', () => {
  it('lets staff change only their own visits that have not started', () => {
    expect(mayChange(booking('scheduled'), STAFF, NOW)).toBe(true)
    expect(mayChange(booking('scheduled', 3), STAFF, NOW)).toBe(false)
    expect(mayChange(booking('scheduled', 2, '2027-03-15T08:00:00+01:00'), STAFF, NOW)).toBe(false)
    expect(mayChange(booking('scheduled', 3), RECEPTION, NOW)).toBe(true)
    expect(mayChange(booking('scheduled'), me(['manage_clients']), NOW)).toBe(false)
  })
})

describe('mayClose', () => {
  it('needs close_visits and lets staff close their own visits, also past ones', () => {
    expect(mayClose(booking('confirmed', 2, PAST), STAFF)).toBe(true)
    expect(mayClose(booking('confirmed', 3), STAFF)).toBe(false)
    expect(mayClose(booking('confirmed', 3), RECEPTION)).toBe(true)
    expect(mayClose(booking('confirmed'), me(['manage_all_bookings']))).toBe(false)
  })
})

describe('mayMessage', () => {
  it('needs the right to the visit, but not a future one', () => {
    expect(mayMessage(booking('completed', 2, PAST), STAFF)).toBe(true)
    expect(mayMessage(booking('completed', 3, PAST), STAFF)).toBe(false)
    expect(mayMessage(booking('completed', 3, PAST), RECEPTION)).toBe(true)
    expect(mayMessage(booking('completed', 2, PAST), me(['close_visits']))).toBe(false)
  })
})

describe('visitActions', () => {
  it('follows the allowed status changes', () => {
    expect(visitActions(booking('scheduled'), RECEPTION, NOW)).toEqual([
      'checkout',
      'move',
      'edit',
      'cancel',
      'confirm',
      'noShow',
    ])
    expect(visitActions(booking('confirmed'), OWNER, NOW)).toEqual([
      'checkout',
      'move',
      'edit',
      'cancel',
      'noShow',
      'delete',
    ])
    expect(visitActions(booking('cancelled_salon'), RECEPTION, NOW)).toEqual(['restore'])
    expect(visitActions(booking('deleted'), OWNER, NOW)).toEqual([])
  })

  it('lets staff close their own past visit, but not change it', () => {
    expect(visitActions(booking('confirmed', 2, PAST), STAFF, NOW)).toEqual(['checkout'])
  })

  it('offers corrections of finished visits only with correct_bookings', () => {
    expect(visitActions(booking('completed'), RECEPTION, NOW)).toEqual([])
    expect(visitActions(booking('completed'), OWNER, NOW)).toEqual(['reopen', 'noShow'])
    expect(visitActions(booking('no_show'), OWNER, NOW)).toEqual(['reopen'])
  })

  it('changes a closed visit only by correcting its checkout', () => {
    expect(visitActions(booking('completed', 2, PAST, SALE), OWNER, NOW)).toEqual(['correctSale'])
    expect(visitActions(booking('completed', 2, PAST, SALE), RECEPTION, NOW)).toEqual([])
  })
})

describe('mayChangePrice', () => {
  it('lets whoever may change or close a planned visit change its price', () => {
    expect(mayChangePrice(booking('scheduled'), RECEPTION, NOW)).toBe(true)
    expect(mayChangePrice(booking('confirmed', 2, PAST), STAFF, NOW)).toBe(true)
    expect(mayChangePrice(booking('confirmed', 3, PAST), STAFF, NOW)).toBe(false)
    expect(mayChangePrice(booking('completed'), OWNER, NOW)).toBe(false)
    expect(mayChangePrice(booking('completed', 2, PAST, SALE), OWNER, NOW)).toBe(false)
  })
})

describe('cancelStatus', () => {
  it('counts every reason but the salon as the client cancelling', () => {
    expect(cancelStatus('salon')).toBe('cancelled_salon')
    expect(cancelStatus('rescheduled')).toBe('cancelled_client')
  })
})

describe('visitWhen', () => {
  it('reads like the panel header of the mockup', () => {
    expect(visitWhen(booking('scheduled'))).toBe('Pn 15.03, 10:00–11:30 (1 h 30 min)')
  })
})

describe('actionLayout', () => {
  const TOMORROW = '2027-03-16T00:15:00+01:00'

  it('has "Rozlicz" as the main action and the everyday ones as buttons, on any day', () => {
    const layout = {
      primary: 'checkout',
      buttons: ['move', 'edit', 'cancel', 'confirm'],
      menu: ['noShow', 'delete'],
    }

    expect(actionLayout(booking('scheduled'), OWNER, true, NOW)).toEqual(layout)
    expect(actionLayout(booking('scheduled', 2, TOMORROW), OWNER, true, NOW)).toEqual(layout)
    expect(actionLayout(booking('confirmed'), OWNER, true, NOW).buttons).toEqual([
      'move',
      'edit',
      'cancel',
    ])
  })

  it('has nothing for a staff member with the default rights', () => {
    expect(actionLayout(booking('scheduled'), me([]), false, NOW)).toEqual({
      primary: null,
      buttons: [],
      menu: [],
    })
  })

  it('shows only what the person may do', () => {
    const books = me(['manage_all_bookings'])

    expect(actionLayout(booking('scheduled'), books, true, NOW)).toEqual({
      primary: null,
      buttons: ['move', 'edit', 'cancel', 'confirm'],
      menu: ['noShow'],
    })
    expect(actionLayout(booking('confirmed', 2, PAST), STAFF, true, NOW)).toEqual({
      primary: 'checkout',
      buttons: [],
      menu: [],
    })
  })

  it('books again after a visit that is over, with the correction as a button', () => {
    expect(actionLayout(booking('completed', 2, PAST, SALE), OWNER, true, NOW)).toEqual({
      primary: 'again',
      buttons: ['correctSale'],
      menu: [],
    })
    expect(actionLayout(booking('cancelled_client'), OWNER, true, NOW)).toEqual({
      primary: 'again',
      buttons: ['restore'],
      menu: ['delete'],
    })
    expect(actionLayout(booking('no_show', 2, PAST), OWNER, true, NOW)).toEqual({
      primary: 'again',
      buttons: ['reopen'],
      menu: [],
    })
  })

  it('has no main action when nothing can be done', () => {
    expect(actionLayout(booking('cancelled_client'), OWNER, false, NOW).primary).toBeNull()
    expect(actionLayout(booking('scheduled', 3), STAFF, true, NOW).primary).toBeNull()
  })
})

describe('visitWhen with parallel services', () => {
  it('counts the time from the first start to the last end once', () => {
    const one = booking('scheduled')
    const visit = {
      ...one,
      items: [
        ...one.items,
        {
          ...one.items[0],
          staff_member: 3,
          ends_at: '2027-03-15T12:00:00+01:00',
          duration_minutes: 120,
        },
      ],
    }

    expect(visitWhen(visit)).toBe('Pn 15.03, 10:00\u201312:00 (2\u00a0h)')
  })
})
