import { describe, expect, it } from 'vitest'

import type { Booking, PlannedPackage } from '../../api/generated/model'
import {
  allCovered,
  bulkVisits,
  type CloseRow,
  groupByDay,
  needsCheckout,
  rowPrice,
  rowWhen,
} from './toClose'

const item = (
  id: number,
  price: string,
  price_max: string | null = null,
  add_ons: { price: string }[] = [],
) => ({
  add_ons,
  id,
  price,
  price_max,
  starts_at: '2026-12-09T16:00:00Z',
})
const booking = (items: ReturnType<typeof item>[], id = 1) =>
  ({ id, version: 3, items }) as unknown as Booking

describe('rows', () => {
  it('takes list prices and waits for a typed price of a range', () => {
    expect(rowPrice(booking([item(1, '120.00'), item(2, '30.50')]), undefined)).toBe(15050)
    expect(rowPrice(booking([item(1, '900.00', '1100.00')]), undefined)).toBeNull()
    expect(rowPrice(booking([item(1, '900.00', '1100.00')]), 95000)).toBe(95000)
  })

  it('sends a visit with several services and a range to the full checkout', () => {
    expect(needsCheckout(booking([item(1, '120.00'), item(2, '900.00', '1100.00')]))).toBe(true)
    expect(needsCheckout(booking([item(1, '900.00', '1100.00')]))).toBe(false)
  })

  it('leaves out what a karnet covers', () => {
    const covered = (visit: Booking, item: number): CloseRow => ({
      ...visit,
      packages: [{ booking_item: item } as PlannedPackage],
    })
    const ranged = booking([item(1, '120.00'), item(2, '900.00', '1100.00')])

    expect(rowPrice(covered(ranged, 2), undefined)).toBe(12000)
    expect(needsCheckout(covered(ranged, 2))).toBe(false)
    expect(needsCheckout(covered(ranged, 1))).toBe(true)
    expect(allCovered(covered(ranged, 1))).toBe(false)
    const single = covered(booking([item(1, '900.00', '1100.00')]), 1)
    expect([allCovered(single), rowPrice(single, undefined)]).toEqual([true, 0])
  })

  it('adds the add-ons, which no karnet covers', () => {
    const lamp = [{ price: '50.00' }]
    const visit = booking([item(1, '120.00', null, lamp)])
    const covered: CloseRow = { ...visit, packages: [{ booking_item: 1 } as PlannedPackage] }
    const ranged = booking([item(1, '900.00', '1100.00', lamp)])

    expect(rowPrice(visit, undefined)).toBe(17000)
    expect([allCovered(covered), rowPrice(covered, undefined)]).toEqual([false, 5000])
    expect([rowPrice(ranged, undefined), rowPrice(ranged, 95000)]).toEqual([null, 100000])
  })

  it('shows the newest day first, with the visits of a day in their order', () => {
    const at = (id: number, starts_at: string) =>
      booking([{ ...item(id, '120.00'), starts_at }], id)
    const rows = [
      at(1, '2026-12-09T08:00:00Z'),
      at(2, '2026-12-09T16:00:00Z'),
      // 0:30 in Warsaw, already the next day.
      at(3, '2026-12-09T23:30:00Z'),
    ]

    expect(
      groupByDay(rows).map(({ day, bookings }) => [day, bookings.map((visit) => visit.id)]),
    ).toEqual([
      ['2026-12-10', [3]],
      ['2026-12-09', [1, 2]],
    ])
    expect(groupByDay([])).toEqual([])
    expect(rowWhen(rows[1])).toBe('17:00')
  })
})

describe('bulkVisits', () => {
  it('sends the oldest visit first, so karnety are used in that order', () => {
    const later = booking([{ ...item(5, '120.00'), starts_at: '2026-12-10T16:00:00Z' }], 1)
    const earlier = booking([item(6, '120.00')], 2)

    expect(bulkVisits([later, earlier], {}, 'card').map((visit) => visit.booking)).toEqual([2, 1])
  })

  it('sends the version, the method and a typed range price', () => {
    const plain = booking([item(5, '120.00')], 1)
    const ranged = booking([item(6, '900.00', '1100.00')], 2)

    expect(bulkVisits([plain, ranged], { 2: { price: 95000, method: 'cash' } }, 'card')).toEqual([
      { booking: 1, version: 3, method: 'card', prices: [] },
      {
        booking: 2,
        version: 3,
        method: 'cash',
        prices: [{ booking_item: 6, list_price: '950.00' }],
      },
    ])
  })
})
