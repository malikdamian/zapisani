import type { PermissionEnum } from '../api/generated/model'
import { hasAllPermissions, hasAnyPermission } from './modules'

/** ``anyOf``: one of the flags is enough; ``allOf``: every flag is needed. */
export type ModuleTab = { path: string; anyOf?: PermissionEnum[]; allOf?: PermissionEnum[] }

/** The tabs of a module the person may open, in the order they are defined. */
export function visibleTabs<K extends string>(
  tabs: Record<K, ModuleTab>,
  permissions: readonly PermissionEnum[],
): (ModuleTab & { key: K })[] {
  return (Object.keys(tabs) as K[])
    .map((key) => ({ key, ...tabs[key] }))
    .filter(
      (tab) =>
        hasAnyPermission(permissions, tab.anyOf) && hasAllPermissions(permissions, tab.allOf),
    )
}

/** The tab the page address is on. */
export function activeTab<T extends { path: string }>(tabs: T[], pathname: string): T | undefined {
  return tabs.find((tab) => pathname.startsWith(tab.path))
}
