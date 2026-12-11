import type { ModuleTab } from '../../layout/moduleTabs'

export const settingsTabs = {
  salon: { path: '/settings/salon', anyOf: ['manage_settings'] },
  team: { path: '/settings/team', anyOf: ['manage_staff'] },
} satisfies Record<string, ModuleTab>
