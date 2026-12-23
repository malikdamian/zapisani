import type { ModuleTab } from '../../layout/moduleTabs'

export const vouchersTabs = {
  vouchers: { path: '/vouchers/list', anyOf: ['cash_desk', 'view_finance'] },
  packages: { path: '/vouchers/packages', anyOf: ['close_visits', 'view_finance'] },
} satisfies Record<string, ModuleTab>
