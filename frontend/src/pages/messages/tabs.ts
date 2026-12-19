import type { ModuleTab } from '../../layout/moduleTabs'

export const messagesTabs = {
  templates: { path: '/messages/templates', anyOf: ['manage_messaging'] },
  settings: { path: '/messages/settings', anyOf: ['manage_messaging'] },
} satisfies Record<string, ModuleTab>
