import dayjs from 'dayjs'

import type { Booking, BulkVisitRequest, PaymentMethodEnum } from '../../api/generated/model'
import { APP_TIME_ZONE, formatHour } from '../../lib/format'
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
  return booking.items.reduce((sum, part) => sum + toCents(part.price ?? '0'), 0)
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

/** "9:00": the day is in the heading of its group. */
export function rowWhen(booking: Booking): string {
  const start = visitStart(booking)
  return start ? formatHour(start) : ''
}

function rowDay(booking: Booking): string {
  const start = visitStart(booking)
  return start ? dayjs(start).tz(APP_TIME_ZONE).format('YYYY-MM-DD') : ''
}

export type DayRows = { day: string; bookings: Booking[] }

/** The list by day, newest first (TEST-5): today's visits are the ones people come here for. In a
 * day the visits stay in their order. */
export function groupByDay(bookings: readonly Booking[]): DayRows[] {
  const days = new Map<string, Booking[]>()
  for (const booking of bookings) {
    const day = rowDay(booking)
    days.set(day, [...(days.get(day) ?? []), booking])
  }
  return [...days]
    .map(([day, rows]) => ({ day, bookings: rows }))
    .sort((a, b) => b.day.localeCompare(a.day))
}
