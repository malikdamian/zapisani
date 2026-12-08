import type { ModuleTab } from '../../layout/moduleTabs'

export const financeTabs = {
  categories: { path: '/finance/categories', anyOf: ['view_finance'] },
} satisfies Record<string, ModuleTab>
