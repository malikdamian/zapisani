import type { PermissionEnum } from '../api/generated/model'

export type ModuleKey =
  | 'calendar'
  | 'clients'
  | 'services'
  | 'staff'
  | 'stations'
  | 'payroll'
  | 'finance'
  | 'vouchers'
  | 'messages'
  | 'reports'
  | 'settings'

export type AppModule = {
  key: ModuleKey
  path: string
  /** A person needs at least one of these permissions; without the list everyone may open it. */
  anyOf?: PermissionEnum[]
  /** A person needs every one of these permissions. */
  allOf?: PermissionEnum[]
  /** Built and usable; the others show in the menu as "wkrótce" and cannot be opened from it. */
  ready?: boolean
}

// Menu order as in the prototype. Modules add their permissions and `ready` when they are built.
export const modules: AppModule[] = [
  { key: 'calendar', path: '/calendar', ready: true },
  { key: 'clients', path: '/clients', ready: true },
  { key: 'services', path: '/services', ready: true },
  { key: 'staff', path: '/staff', ready: true },
  { key: 'stations', path: '/stations', ready: true },
  {
    key: 'payroll',
    path: '/payroll',
    allOf: ['view_finance', 'view_all_earnings'],
    ready: true,
  },
  { key: 'finance', path: '/finance', anyOf: ['view_finance', 'cash_desk'], ready: true },
  { key: 'vouchers', path: '/vouchers', anyOf: ['cash_desk', 'view_finance'], ready: true },
  // Not built yet; shown as "wkrótce" only to those who book for everyone, not to staff.
  { key: 'messages', path: '/messages', anyOf: ['manage_all_bookings'] },
  { key: 'reports', path: '/reports', anyOf: ['view_finance'], ready: true },
  {
    key: 'settings',
    path: '/settings',
    anyOf: ['manage_settings', 'manage_staff'],
    ready: true,
  },
]

// The calendar is the start page; without it the next ready module.
const START_ORDER: ModuleKey[] = ['calendar', 'finance', 'staff', 'settings']

/** Where "/" leads: the first ready module of START_ORDER that the person may open. */
export function startPath(permissions: readonly PermissionEnum[]): string {
  const usable = visibleModules(permissions).filter((module) => module.ready)
  const start = START_ORDER.flatMap((key) => usable.filter((module) => module.key === key))[0]
  return start?.path ?? modules[0].path
}

export function hasAllPermissions(
  permissions: readonly PermissionEnum[],
  allOf: readonly PermissionEnum[] | undefined,
): boolean {
  return (allOf ?? []).every((permission) => permissions.includes(permission))
}

export function hasAnyPermission(
  permissions: readonly PermissionEnum[],
  anyOf: readonly PermissionEnum[] | undefined,
): boolean {
  return !anyOf || anyOf.some((permission) => permissions.includes(permission))
}

export function visibleModules(permissions: readonly PermissionEnum[]): AppModule[] {
  return modules.filter(
    (module) =>
      hasAnyPermission(permissions, module.anyOf) && hasAllPermissions(permissions, module.allOf),
  )
}

/** The menu: usable modules first, then those still to come. */
export function menuModules(permissions: readonly PermissionEnum[]): {
  ready: AppModule[]
  soon: AppModule[]
} {
  const visible = visibleModules(permissions)
  return {
    ready: visible.filter((module) => module.ready),
    soon: visible.filter((module) => !module.ready),
  }
}
