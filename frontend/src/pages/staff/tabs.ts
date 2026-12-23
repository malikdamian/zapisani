import type { ModuleTab } from '../../layout/moduleTabs'

export const staffTabs = {
  people: { path: '/staff/people', anyOf: ['manage_staff'] },
  schedule: { path: '/staff/schedule' },
  timeOff: { path: '/staff/time-off' },
} satisfies Record<string, ModuleTab>
