import type { ModuleTab } from '../../layout/moduleTabs'

export const financeTabs = {
  dashboard: { path: '/finance/dashboard', anyOf: ['view_finance'] },
  revenue: { path: '/finance/revenue', anyOf: ['view_finance'] },
  expenses: { path: '/finance/expenses', anyOf: ['view_finance'] },
  recurring: { path: '/finance/recurring', anyOf: ['view_finance'] },
  staffCosts: { path: '/finance/staff-costs', allOf: ['view_finance', 'view_all_earnings'] },
  categories: { path: '/finance/categories', anyOf: ['view_finance'] },
} satisfies Record<string, ModuleTab>
