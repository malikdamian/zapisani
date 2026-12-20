import type { Booking, BookingItem, ItemInputRequest, Me } from '../../api/generated/model'
import { type CalendarEvent, isActive, visitItems } from './calendar'
import { mayChange } from './visitActions'

/** Moving visits by drag and drop (CAL-10, DECISIONS.md "Main calendar view"). */

/** A tile dropped or resized in the calendar, in real moments (not calendar time). */
export type Move = {
  booking: Booking
  item: BookingItem
  start: Date
  end: Date
  person: number
  resize: boolean
}

/** "visit": the whole visit keeps its gaps; "item": only the dragged service. */
export type MoveScope = 'visit' | 'item'

const MOVABLE = new Set<Booking['status']>(['scheduled', 'confirmed'])

/** Only scheduled and confirmed visits move, and only for people who may change them. */
export function canDrag(booking: Booking, me: Me, now = new Date()): boolean {
  return MOVABLE.has(booking.status) && mayChange(booking, me, now)
}

/** With manage_own_bookings a person moves visits only within her own column. */
export function mayDropOn(me: Pick<Me, 'permissions' | 'staff_member'>, person: number): boolean {
  return me.permissions.includes('manage_all_bookings') || person === me.staff_member
}

/** Whether to ask "the whole visit or this service": a plain move in time of one service of a
 * visit with several. Moving to another person or resizing changes only that service. */
export function asksScope(move: Move): boolean {
  return move.booking.items.length > 1 && !move.resize && move.person === move.item.staff_member
}

function itemRequest(item: BookingItem): ItemInputRequest {
  return {
    service: item.service,
    staff_member: item.staff_member,
    starts_at: item.starts_at,
    duration_minutes: item.duration_minutes,
    resource: item.resource ?? null,
  }
}

/** The items to save. A moved service gets its station chosen again, the person's own first. */
export function movedItems(move: Move, scope: MoveScope): ItemInputRequest[] {
  const delta = move.start.getTime() - new Date(move.item.starts_at).getTime()
  return visitItems(move.booking).map((item) => {
    if (item.id === move.item.id) {
      return {
        service: item.service,
        staff_member: move.person,
        starts_at: move.start.toISOString(),
        duration_minutes: Math.round((move.end.getTime() - move.start.getTime()) / 60_000),
        resource: null,
      }
    }
    if (scope === 'item') return itemRequest(item)
    return {
      ...itemRequest(item),
      starts_at: new Date(new Date(item.starts_at).getTime() + delta).toISOString(),
      resource: null,
    }
  })
}

/** The visit as it was, for "Cofnij". */
export function originalItems(booking: Booking): ItemInputRequest[] {
  return visitItems(booking).map(itemRequest)
}

/** Whether the person is busy with another active visit then (rule 1), for the drag preview.
 * Stations (rule 2) are left to the server. */
export function previewClash(
  events: readonly Pick<CalendarEvent, 'booking' | 'item'>[],
  booking: number,
  person: number,
  start: Date,
  end: Date,
): boolean {
  return events.some(
    ({ booking: other, item }) =>
      other.id !== booking &&
      isActive(other.status) &&
      item.staff_member === person &&
      new Date(item.starts_at) < end &&
      start < new Date(item.ends_at),
  )
}
