import type { PermissionEnum } from '../api/generated/model'
import { hasAnyPermission } from './modules'

export type ModuleTab = { path: string; anyOf?: PermissionEnum[] }

/** The tabs of a module the person may open, in the order they are defined. */
export function visibleTabs<K extends string>(
  tabs: Record<K, ModuleTab>,
  permissions: readonly PermissionEnum[],
): (ModuleTab & { key: K })[] {
  return (Object.keys(tabs) as K[])
    .map((key) => ({ key, ...tabs[key] }))
    .filter((tab) => hasAnyPermission(permissions, tab.anyOf))
}
