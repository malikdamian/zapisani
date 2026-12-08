import type { ModuleTab } from '../../layout/moduleTabs'

export const settingsTabs = {
  team: { path: '/settings/team', anyOf: ['manage_staff'] },
} satisfies Record<string, ModuleTab>
