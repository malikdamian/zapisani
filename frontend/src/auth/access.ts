import type { Me, PermissionEnum } from '../api/generated/model'

/** What a person sees of visits and clients: the same rules as `core/permissions.py` in the API,
 * which enforces them. */
type Member = Pick<Me, 'permissions'>

export const SEES_EVERYONE: PermissionEnum[] = ['view_all_bookings', 'manage_all_bookings']
export const READS_CLIENTS: PermissionEnum[] = [...SEES_EVERYONE, 'manage_clients']
export const BOOKS_VISITS: PermissionEnum[] = ['manage_own_bookings', 'manage_all_bookings']

/** The month schedule and time off. */
export const READS_SCHEDULE: PermissionEnum[] = [
  'edit_own_schedule',
  'view_all_schedules',
  'edit_all_schedules',
]

const hasOne = (me: Member, flags: readonly PermissionEnum[]) =>
  flags.some((flag) => me.permissions.includes(flag))

/** Everyone's visits; without it only one's own. */
export const seesEveryone = (me: Member) => hasOne(me, SEES_EVERYONE)

/** The client list and the client card. */
export const readsClients = (me: Member) => hasOne(me, READS_CLIENTS)

/** Checking out the visits one books. */
export const closesVisits = (me: Member) =>
  hasOne(me, BOOKS_VISITS) && me.permissions.includes('close_visits')

/** Everything about a visit; without it only the hour, the client's name and alert and one's own
 * services (UXR-8). */
export const seesVisitDetails = (me: Member) =>
  seesEveryone(me) || me.permissions.includes('manage_own_bookings')

/** Looking a client up by name or phone. */
export const findsClients = (me: Member) => readsClients(me) || hasOne(me, BOOKS_VISITS)
