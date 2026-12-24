import type { Me, Membership, PermissionEnum } from '../../../api/generated/model'

/** The flags in the edit form. A new flag goes into one group (a test checks it). */
export const PERMISSION_GROUPS = [
  {
    key: 'finance',
    permissions: [
      'cash_desk',
      'view_finance',
      'manage_finance',
      'view_own_earnings',
      'view_all_earnings',
    ],
  },
  {
    key: 'schedule',
    permissions: ['edit_own_schedule', 'view_all_schedules', 'edit_all_schedules'],
  },
  {
    key: 'clients',
    permissions: ['manage_clients', 'treatment_records', 'remove_client_data'],
  },
  {
    key: 'bookings',
    permissions: [
      'view_all_bookings',
      'manage_own_bookings',
      'close_visits',
      'manage_all_bookings',
      'override_booking_rules',
      'correct_bookings',
      'delete_bookings',
    ],
  },
  {
    key: 'salon',
    permissions: ['manage_staff', 'manage_services', 'manage_settings', 'export_data'],
  },
  {
    key: 'messaging',
    permissions: ['manage_messaging'],
  },
] as const satisfies readonly { key: string; permissions: readonly PermissionEnum[] }[]

/** The backend rule, so the form offers only changes it accepts. */
export function canChangePermissions(
  before: readonly PermissionEnum[],
  after: readonly PermissionEnum[],
  actor: readonly PermissionEnum[],
): boolean {
  const added = after.filter((permission) => !before.includes(permission))
  const removed = before.filter((permission) => !after.includes(permission))
  return [...added, ...removed].every((permission) => actor.includes(permission))
}

export type MemberAction =
  'staffProfile' | 'edit' | 'resendInvitation' | 'deactivate' | 'activate' | 'history'

/** Nobody changes the owner's account or their own, but everyone's history can be seen.
 * An account linked to a person also opens her staff profile. */
export function memberActions(member: Membership, me: Me): MemberAction[] {
  const profile: MemberAction[] = member.staff_member ? ['staffProfile'] : []
  if (member.role === 'owner' || member.email === me.email) return [...profile, 'history']
  const actions: MemberAction[] = [...profile, 'edit']
  if (member.status === 'invited') actions.push('resendInvitation')
  actions.push(member.is_active ? 'deactivate' : 'activate', 'history')
  return actions
}
