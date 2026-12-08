import type { ModuleTab } from '../../layout/moduleTabs'

export const financeTabs = {
  expenses: { path: '/finance/expenses', anyOf: ['view_finance'] },
  categories: { path: '/finance/categories', anyOf: ['view_finance'] },
} satisfies Record<string, ModuleTab>
