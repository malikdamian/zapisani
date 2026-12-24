import type { ModuleTab } from '../../layout/moduleTabs'

export const messagesTabs = {
  log: { path: '/messages/log', anyOf: ['manage_messaging'] },
  campaigns: { path: '/messages/campaigns', anyOf: ['manage_messaging'] },
  templates: { path: '/messages/templates', anyOf: ['manage_messaging'] },
  care: { path: '/messages/care', anyOf: ['manage_messaging'] },
  settings: { path: '/messages/settings', anyOf: ['manage_messaging'] },
} satisfies Record<string, ModuleTab>
