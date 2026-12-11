import type { ModuleTab } from '../../layout/moduleTabs'

export const staffTabs = {
  people: { path: '/staff/people', anyOf: ['manage_staff'] },
  schedule: { path: '/staff/schedule' },
} satisfies Record<string, ModuleTab>
