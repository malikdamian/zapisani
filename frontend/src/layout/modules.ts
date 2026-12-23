import type { PermissionEnum } from '../api/generated/model'
import { BOOKS_VISITS, READS_CLIENTS } from '../auth/access'
import { financeTabs } from '../pages/finance/tabs'

export type ModuleKey =
  | 'calendar'
  | 'clients'
  | 'services'
  | 'staff'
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

// Modules add their permissions and `ready` when they are built; menuGroups orders the menu.
export const modules: AppModule[] = [
  { key: 'calendar', path: '/calendar', ready: true },
  { key: 'clients', path: '/clients', anyOf: READS_CLIENTS, ready: true },
  {
    key: 'services',
    path: '/services',
    anyOf: ['manage_services', 'view_all_bookings', ...BOOKS_VISITS],
    ready: true,
  },
  { key: 'staff', path: '/staff', ready: true },
  {
    key: 'payroll',
    path: '/payroll',
    allOf: ['view_finance', 'view_all_earnings'],
    ready: true,
  },
  { key: 'finance', path: '/finance', anyOf: ['view_finance', 'cash_desk'], ready: true },
  { key: 'vouchers', path: '/vouchers', anyOf: ['cash_desk', 'view_finance'], ready: true },
  { key: 'messages', path: '/messages', anyOf: ['manage_messaging'], ready: true },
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

/** Whoever plans or manages the team; for others the module holds only their own schedule. */
export const TEAM: PermissionEnum[] = ['view_all_schedules', 'edit_all_schedules', 'manage_staff']

export type MenuItem = Omit<AppModule, 'key'> & { key: ModuleKey | 'cashDesk' | 'mySchedule' }
export type MenuGroup = { key: 'daily' | 'salon' | 'money' | 'settings'; items: MenuItem[] }

// What people open every day comes first (UX-2).
const MENU: { key: MenuGroup['key']; items: MenuItem['key'][] }[] = [
  { key: 'daily', items: ['calendar', 'clients', 'cashDesk', 'vouchers'] },
  { key: 'salon', items: ['services', 'staff', 'mySchedule', 'messages'] },
  { key: 'money', items: ['finance', 'payroll', 'reports'] },
  { key: 'settings', items: ['settings'] },
]

/** The side menu: the groups with something the person may open. */
export function menuGroups(permissions: readonly PermissionEnum[]): MenuGroup[] {
  const items = visibleModules(permissions)
    // With Kasa alone, Finanse would lead to the same page as the Kasa entry.
    .filter((module) => module.key !== 'finance' || permissions.includes('view_finance'))
    .map((module): MenuItem =>
      module.key === 'staff' && !hasAnyPermission(permissions, TEAM)
        ? { ...module, key: 'mySchedule' }
        : module,
    )
  if (hasAnyPermission(permissions, financeTabs.cashDesk.anyOf)) {
    items.push({ key: 'cashDesk', path: financeTabs.cashDesk.path, ready: true })
  }
  return MENU.map((group) => ({
    key: group.key,
    items: group.items.flatMap((key) => items.filter((item) => item.key === key)),
  })).filter((group) => group.items.length > 0)
}

/** The menu item of the page address: the longest path, so Kasa wins over Finanse. */
export function activeMenuItem(groups: readonly MenuGroup[], pathname: string) {
  return groups
    .flatMap((group) => group.items)
    .filter((item) => pathname === item.path || pathname.startsWith(`${item.path}/`))
    .sort((first, second) => second.path.length - first.path.length)[0]?.key
}
