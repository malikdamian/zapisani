import dayjs from 'dayjs'

import type { Booking, BulkVisitRequest, PaymentMethodEnum } from '../../api/generated/model'
import { APP_TIME_ZONE } from '../../lib/format'
import { fromCents, toCents } from '../../lib/money'
import { visitStart } from './calendar'

/** Do rozliczenia (CHK-4, mockup "Do rozliczenia"): closing past visits at list prices. */

/** A visit with several services and a price range needs the full checkout. */
export function needsCheckout(booking: Booking): boolean {
  return booking.items.length > 1 && booking.items.some((item) => item.price_max)
}

/** The row's price in grosze: the typed one for a range, else the list prices; null while a
 * range waits for its price. */
export function rowPrice(booking: Booking, typed: number | null | undefined): number | null {
  const [item] = booking.items
  if (booking.items.length === 1 && item?.price_max) return typed ?? null
  return booking.items.reduce((sum, part) => sum + toCents(part.price), 0)
}

export function hasRange(booking: Booking): boolean {
  const [item, ...more] = booking.items
  return more.length === 0 && Boolean(item?.price_max)
}

export type RowInput = { price?: number | null; method?: PaymentMethodEnum }

export function bulkVisits(
  bookings: readonly Booking[],
  inputs: Record<number, RowInput>,
  method: PaymentMethodEnum,
): BulkVisitRequest[] {
  return bookings.map((booking) => {
    const input = inputs[booking.id] ?? {}
    const price = hasRange(booking) ? (input.price ?? null) : null
    // A typed price exists only for a visit of one service with a range.
    const [item] = booking.items
    return {
      booking: booking.id,
      version: booking.version,
      method: input.method ?? method,
      prices: price === null ? [] : [{ booking_item: item.id, list_price: fromCents(price) }],
    }
  })
}

/** "Śr 9.12, 17:00". */
export function rowWhen(booking: Booking): string {
  const start = visitStart(booking)
  if (!start) return ''
  const text = dayjs(start).tz(APP_TIME_ZONE).format('dd D.MM, HH:mm')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** Visits from before today, which the list marks. */
export function fromEarlierDay(booking: Booking, today: string): boolean {
  const start = visitStart(booking)
  return Boolean(start) && dayjs(start).tz(APP_TIME_ZONE).format('YYYY-MM-DD') < today
}
