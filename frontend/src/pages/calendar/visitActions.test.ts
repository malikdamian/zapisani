import { describe, expect, it } from 'vitest'

import type { Booking, Me } from '../../api/generated/model'
import { cancelStatus, mayChange, visitActions, visitWhen } from './visitActions'

const NOW = new Date('2027-03-15T09:00:00+01:00')

const booking = (status: Booking['status'], staff = 2, start = '2027-03-15T10:00:00+01:00') =>
  ({
    id: 1,
    status,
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
  'manage_own_bookings',
  'manage_all_bookings',
  'correct_bookings',
  'delete_bookings',
])
const RECEPTION = me(['manage_own_bookings', 'manage_all_bookings'])
const STAFF = me(['manage_own_bookings'])

describe('mayChange', () => {
  it('lets staff change only their own visits that have not started', () => {
    expect(mayChange(booking('scheduled'), STAFF, NOW)).toBe(true)
    expect(mayChange(booking('scheduled', 3), STAFF, NOW)).toBe(false)
    expect(mayChange(booking('scheduled', 2, '2027-03-15T08:00:00+01:00'), STAFF, NOW)).toBe(false)
    expect(mayChange(booking('scheduled', 3), RECEPTION, NOW)).toBe(true)
    expect(mayChange(booking('scheduled'), me(['manage_clients']), NOW)).toBe(false)
  })
})

describe('visitActions', () => {
  it('follows the allowed status changes', () => {
    expect(visitActions(booking('scheduled'), RECEPTION, NOW)).toEqual([
      'confirm',
      'complete',
      'noShow',
      'cancel',
      'edit',
    ])
    expect(visitActions(booking('confirmed'), OWNER, NOW)).toEqual([
      'complete',
      'noShow',
      'cancel',
      'edit',
      'delete',
    ])
    expect(visitActions(booking('cancelled_salon'), RECEPTION, NOW)).toEqual(['restore'])
    expect(visitActions(booking('deleted'), OWNER, NOW)).toEqual([])
  })

  it('offers corrections of finished visits only with correct_bookings', () => {
    expect(visitActions(booking('completed'), RECEPTION, NOW)).toEqual([])
    expect(visitActions(booking('completed'), OWNER, NOW)).toEqual(['reopen', 'noShow'])
    expect(visitActions(booking('no_show'), OWNER, NOW)).toEqual(['complete', 'reopen'])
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
    expect(visitWhen(booking('scheduled'))).toBe('Pn 15.03, 10:00–11:30 (1\u00a0h 30\u00a0min)')
  })
})
