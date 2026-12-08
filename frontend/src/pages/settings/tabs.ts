import type { PermissionEnum } from '../../api/generated/model'
import { hasAnyPermission } from '../../layout/modules'

export type SettingsTabKey = 'team'

type SettingsTab = { path: string; anyOf: PermissionEnum[] }

export const settingsTabs: Record<SettingsTabKey, SettingsTab> = {
  team: { path: '/settings/team', anyOf: ['manage_staff'] },
}

export function visibleSettingsTabs(
  permissions: readonly PermissionEnum[],
): (SettingsTab & { key: SettingsTabKey })[] {
  return (Object.keys(settingsTabs) as SettingsTabKey[])
    .map((key) => ({ key, ...settingsTabs[key] }))
    .filter((tab) => hasAnyPermission(permissions, tab.anyOf))
}
