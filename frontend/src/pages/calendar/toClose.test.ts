import { describe, expect, it } from 'vitest'

import type { Booking } from '../../api/generated/model'
import { bulkVisits, fromEarlierDay, needsCheckout, rowPrice, rowWhen } from './toClose'

const item = (id: number, price: string, price_max: string | null = null) => ({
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

  it('reads like the mockup and marks earlier days', () => {
    const visit = booking([item(1, '120.00')])

    expect(rowWhen(visit)).toBe('Śr 9.12, 17:00')
    expect(fromEarlierDay(visit, '2026-12-11')).toBe(true)
    expect(fromEarlierDay(visit, '2026-12-09')).toBe(false)
  })
})

describe('bulkVisits', () => {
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
