import dayjs from 'dayjs'

import type { Booking, BookingStatusEnum, CancelReasonEnum, Me } from '../../api/generated/model'
import { APP_TIME_ZONE, formatDuration, formatTime } from '../../lib/format'
import { visitEnd } from './calendar'

/** The buttons of the visit panel (mockup "Kalendarz"), as DECISIONS.md "Appointment statuses"
 * allows them. */
export type VisitAction =
  | 'confirm'
  | 'checkout'
  | 'noShow'
  | 'cancel'
  | 'edit'
  | 'move'
  | 'restore'
  | 'reopen'
  | 'delete'
  | 'correctSale'

/** The status each action sets; cancelling takes it from the reason, checkout completes the visit. */
export const ACTION_STATUS: Record<
  Exclude<VisitAction, 'cancel' | 'edit' | 'move' | 'checkout' | 'correctSale'>,
  BookingStatusEnum
> = {
  confirm: 'confirmed',
  noShow: 'no_show',
  restore: 'scheduled',
  reopen: 'scheduled',
  delete: 'deleted',
}

export const CANCEL_REASONS: readonly CancelReasonEnum[] = [
  'client',
  'salon',
  'rescheduled',
  'other',
]

/** "Odwołał salon" is the salon's cancellation; every other reason counts as the client's. */
export function cancelStatus(reason: CancelReasonEnum): BookingStatusEnum {
  return reason === 'salon' ? 'cancelled_salon' : 'cancelled_client'
}

export function visitStart(booking: Booking): Date | null {
  const starts = booking.items.map((item) => new Date(item.starts_at).getTime())
  return starts.length ? new Date(Math.min(...starts)) : null
}

/** The API's rule: everyone's visits with manage_all_bookings, otherwise only her own future ones. */
export function mayChange(booking: Booking, me: Me, now = new Date()): boolean {
  if (me.permissions.includes('manage_all_bookings')) return true
  if (!me.permissions.includes('manage_own_bookings') || me.staff_member === null) return false
  const own = booking.items.every((item) => item.staff_member === me.staff_member)
  const start = visitStart(booking)
  return own && start !== null && start >= now
}

/** Sending or skipping a visit's message: the right to the visit's people, at any time (the API
 * checks the same; a message changes nothing of the visit). */
export function mayMessage(booking: Booking, me: Me): boolean {
  if (me.permissions.includes('manage_all_bookings')) return true
  if (!me.permissions.includes('manage_own_bookings') || me.staff_member === null) return false
  return booking.items.every((item) => item.staff_member === me.staff_member)
}

/** Closing needs close_visits and the right to the visit's people; a past visit may be closed. */
export function mayClose(booking: Booking, me: Me): boolean {
  if (!me.permissions.includes('close_visits')) return false
  if (me.permissions.includes('manage_all_bookings')) return true
  if (!me.permissions.includes('manage_own_bookings') || me.staff_member === null) return false
  return booking.items.every((item) => item.staff_member === me.staff_member)
}

/** Who may change or close a planned visit may change its prices (FIX-3, as the API). */
export function mayChangePrice(booking: Booking, me: Me, now = new Date()): boolean {
  const open = booking.status === 'scheduled' || booking.status === 'confirmed'
  return open && !booking.sale && (mayChange(booking, me, now) || mayClose(booking, me))
}

export function visitActions(booking: Booking, me: Me, now = new Date()): VisitAction[] {
  const open = booking.status === 'scheduled' || booking.status === 'confirmed'
  const closes: VisitAction[] = open && mayClose(booking, me) ? ['checkout'] : []
  const corrects = me.permissions.includes('correct_bookings')
  // A closed visit changes only by correcting its checkout.
  if (booking.sale) return corrects ? ['correctSale'] : []
  if (!mayChange(booking, me, now)) return closes
  const deletes: VisitAction[] = me.permissions.includes('delete_bookings') ? ['delete'] : []
  switch (booking.status) {
    case 'scheduled':
      return [...closes, 'move', 'edit', 'cancel', 'confirm', 'noShow', ...deletes]
    case 'confirmed':
      return [...closes, 'move', 'edit', 'cancel', 'noShow', ...deletes]
    case 'cancelled_client':
    case 'cancelled_salon':
      return ['restore', ...deletes]
    case 'completed':
      return corrects ? ['reopen', 'noShow'] : []
    case 'no_show':
      return corrects ? ['reopen'] : []
    default:
      return []
  }
}

/** "Pn 15.03, 10:00–11:00 (1 h)". */
export function visitWhen(booking: Booking): string {
  const start = visitStart(booking)
  const end = visitEnd(booking)
  if (!start || !end) return ''
  const day = dayjs(start).tz(APP_TIME_ZONE).format('dd DD.MM')
  // From the first start to the last end: parallel services do not add up.
  const minutes = dayjs(end).diff(dayjs(start), 'minute')
  return `${day.charAt(0).toUpperCase()}${day.slice(1)}, ${formatTime(start)}–${formatTime(end)} (${formatDuration(minutes)})`
}

/** How the panel shows its actions: "Rozlicz" as the large main one, the everyday ones as equal
 * buttons under it, and the rest in the "…" menu (UXR-3). */
export type ActionLayout = {
  /** "again" is "Umów ponownie", the next step after a visit that is over. */
  primary: VisitAction | 'again' | null
  buttons: VisitAction[]
  menu: VisitAction[]
}

// "Usuń" stays last in the menu.
const MENU_ACTIONS: readonly VisitAction[] = ['noShow', 'delete']

/** `mayBook`: whether "Umów ponownie" is possible. */
export function actionLayout(
  booking: Booking,
  me: Me,
  mayBook: boolean,
  now = new Date(),
): ActionLayout {
  const actions = visitActions(booking, me, now)
  const open = booking.status === 'scheduled' || booking.status === 'confirmed'
  const primary = actions.includes('checkout') ? 'checkout' : mayBook && !open ? 'again' : null
  const menu = MENU_ACTIONS.filter((action) => actions.includes(action))
  const buttons = actions.filter((action) => action !== primary && !menu.includes(action))
  return { primary, buttons, menu }
}
