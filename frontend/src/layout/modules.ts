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
}

// Menu order as in the prototype. Modules add their permissions here when they are built.
export const modules: AppModule[] = [
  { key: 'calendar', path: '/calendar' },
  { key: 'clients', path: '/clients' },
  { key: 'services', path: '/services' },
  { key: 'staff', path: '/staff' },
  { key: 'stations', path: '/stations' },
  { key: 'payroll', path: '/payroll' },
  { key: 'finance', path: '/finance', anyOf: ['view_finance'] },
  { key: 'vouchers', path: '/vouchers' },
  { key: 'messages', path: '/messages' },
  { key: 'reports', path: '/reports' },
  { key: 'settings', path: '/settings', anyOf: ['manage_settings', 'manage_staff'] },
]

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
  return modules.filter((module) => hasAnyPermission(permissions, module.anyOf))
}
