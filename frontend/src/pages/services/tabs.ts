import type { ModuleTab } from '../../layout/moduleTabs'

export const servicesTabs = {
  priceList: { path: '/services/price-list' },
  import: { path: '/services/import', anyOf: ['manage_services'] },
} satisfies Record<string, ModuleTab>
