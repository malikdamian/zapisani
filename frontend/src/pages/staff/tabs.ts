import { READS_SCHEDULE } from '../../auth/access'
import type { ModuleTab } from '../../layout/moduleTabs'

export const staffTabs = {
  people: { path: '/staff/people', anyOf: ['manage_staff'] },
  schedule: { path: '/staff/schedule', anyOf: READS_SCHEDULE },
  timeOff: { path: '/staff/time-off', anyOf: READS_SCHEDULE },
} satisfies Record<string, ModuleTab>
