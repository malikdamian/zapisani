import type { ModuleTab } from '../../layout/moduleTabs'
import type { PeriodMode } from './period'

/** ``period``: how the tab shows the module's period; ``null`` when the tab has none. */
type FinanceTab = ModuleTab & { period: PeriodMode | null }

export const financeTabs = {
  dashboard: { path: '/finance/dashboard', anyOf: ['view_finance'], period: 'any' },
  // The only tab of the front desk: it needs no other Finance permission.
  cashDesk: { path: '/finance/cash-desk', anyOf: ['cash_desk'], period: null },
  revenue: { path: '/finance/revenue', anyOf: ['view_finance'], period: 'month' },
  // One month, or a year or a range from the dashboard's links.
  expenses: { path: '/finance/expenses', anyOf: ['view_finance'], period: 'any' },
  recurring: { path: '/finance/recurring', anyOf: ['view_finance'], period: null },
  staffCosts: {
    path: '/finance/staff-costs',
    allOf: ['view_finance', 'view_all_earnings'],
    period: 'month',
  },
  categories: { path: '/finance/categories', anyOf: ['view_finance'], period: null },
} satisfies Record<string, FinanceTab>

export type FinanceTabKey = keyof typeof financeTabs
