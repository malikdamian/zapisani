import type { ModuleTab } from '../../layout/moduleTabs'

export const servicesTabs = {
  priceList: { path: '/services/price-list' },
  packages: { path: '/services/packages', anyOf: ['manage_services', 'close_visits'] },
  stations: { path: '/services/stations' },
  import: { path: '/services/import', anyOf: ['manage_services'] },
} satisfies Record<string, ModuleTab>
