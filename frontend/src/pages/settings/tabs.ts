import type { ModuleTab } from '../../layout/moduleTabs'

/** The sections of Ustawienia, each with its own address (UX-6). */
export const settingsTabs = {
  hours: { path: '/settings/hours', anyOf: ['manage_settings'] },
  calendar: { path: '/settings/calendar', anyOf: ['manage_settings'] },
  checkout: { path: '/settings/checkout', anyOf: ['manage_settings'] },
  online: { path: '/settings/online', anyOf: ['manage_settings'] },
  forms: { path: '/settings/forms', anyOf: ['manage_settings', 'remove_client_data'] },
  // Only for people who may see Wynagrodzenia too.
  payrollRates: {
    path: '/settings/payroll-rates',
    allOf: ['manage_settings', 'view_finance', 'view_all_earnings'],
  },
  team: { path: '/settings/team', anyOf: ['manage_staff'] },
  import: { path: '/settings/import', anyOf: ['manage_settings'] },
} satisfies Record<string, ModuleTab>
