import dayjs from 'dayjs'

import type {
  Booking,
  BookingItem,
  BulkVisitRequest,
  PaymentMethodEnum,
  PlannedPackage,
} from '../../api/generated/model'
import { APP_TIME_ZONE, formatHour } from '../../lib/format'
import { fromCents, toCents } from '../../lib/money'
import { visitStart } from './calendar'

/** Do rozliczenia (CHK-4, mockup "Do rozliczenia"): closing past visits at list prices. */

/** A visit with the karnety that will pay for its services. */
export type CloseRow = Booking & { packages?: readonly PlannedPackage[] }

/** The services the client pays for; a karnet covers the others. */
function paidItems(booking: CloseRow): BookingItem[] {
  return booking.items.filter(
    (item) => !booking.packages?.some((planned) => planned.booking_item === item.id),
  )
}

/** What the add-ons cost, in grosze: no karnet covers them. */
export function addOnsPrice(booking: CloseRow): number {
  return booking.items
    .flatMap((item) => item.add_ons)
    .reduce((sum, addOn) => sum + toCents(addOn.price ?? '0'), 0)
}

/** Whether karnety pay for the whole visit. */
export function allCovered(booking: CloseRow): boolean {
  return booking.items.length > 0 && paidItems(booking).length === 0 && addOnsPrice(booking) === 0
}

/** A visit with several services and a price range needs the full checkout. */
export function needsCheckout(booking: CloseRow): boolean {
  return booking.items.length > 1 && paidItems(booking).some((item) => item.price_max)
}

/** What the client pays in grosze: the typed price for a range, else the list prices of what no
 * karnet covers, with the add-ons; null while a range waits for its price. */
export function rowPrice(booking: CloseRow, typed: number | null | undefined): number | null {
  const extras = addOnsPrice(booking)
  if (hasRange(booking)) return typed == null ? null : typed + extras
  return paidItems(booking).reduce((sum, part) => sum + toCents(part.price ?? '0'), extras)
}

export function hasRange(booking: CloseRow): boolean {
  const [item] = paidItems(booking)
  return booking.items.length === 1 && Boolean(item?.price_max)
}

export type RowInput = { price?: number | null; method?: PaymentMethodEnum }

export function bulkVisits(
  bookings: readonly CloseRow[],
  inputs: Record<number, RowInput>,
  method: PaymentMethodEnum,
): BulkVisitRequest[] {
  // Oldest first, as the list plans the karnety: the earlier visit takes the earlier treatment.
  const inOrder = [...bookings].sort(
    (a, b) => dayjs(visitStart(a)).valueOf() - dayjs(visitStart(b)).valueOf(),
  )
  return inOrder.map((booking) => {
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

export type DayRows<B> = { day: string; bookings: B[] }

/** The list by day, newest first (TEST-5): today's visits are the ones people come here for. In a
 * day the visits stay in their order. */
export function groupByDay<B extends Booking>(bookings: readonly B[]): DayRows<B>[] {
  const days = new Map<string, B[]>()
  for (const booking of bookings) {
    const day = rowDay(booking)
    days.set(day, [...(days.get(day) ?? []), booking])
  }
  return [...days]
    .map(([day, rows]) => ({ day, bookings: rows }))
    .sort((a, b) => b.day.localeCompare(a.day))
}
