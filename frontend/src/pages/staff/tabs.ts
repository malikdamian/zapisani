import type { ModuleTab } from '../../layout/moduleTabs'

export const staffTabs = {
  people: { path: '/staff/people', anyOf: ['manage_staff'] },
} satisfies Record<string, ModuleTab>
