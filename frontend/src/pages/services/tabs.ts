import type { ModuleTab } from '../../layout/moduleTabs'

export const servicesTabs = {
  priceList: { path: '/services/price-list' },
  addOns: { path: '/services/add-ons' },
  packages: { path: '/services/packages', anyOf: ['manage_services', 'close_visits'] },
  forms: { path: '/services/forms', anyOf: ['manage_services'] },
  stations: { path: '/services/stations' },
  import: { path: '/services/import', anyOf: ['manage_services'] },
} satisfies Record<string, ModuleTab>
