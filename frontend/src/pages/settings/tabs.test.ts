import { describe, expect, it } from 'vitest'

import { PermissionEnum } from '../../api/generated/model'
import { visibleTabs } from '../../layout/moduleTabs'
import { settingsTabs } from './tabs'

const keys = (permissions: PermissionEnum[]) =>
  visibleTabs(settingsTabs, permissions).map(({ key }) => key)

describe('settings sections', () => {
  it('shows every section to a person with all permissions', () => {
    expect(keys(Object.values(PermissionEnum))).toHaveLength(8)
  })

  it('hides the payroll rates from those who may not see payroll', () => {
    expect(keys(['manage_settings'])).toEqual([
      'hours',
      'calendar',
      'checkout',
      'online',
      'forms',
      'import',
    ])
    expect(keys(['manage_settings', 'view_finance'])).not.toContain('payrollRates')
    expect(keys(['view_finance', 'view_all_earnings'])).toEqual([])
  })

  it('gives the list of old forms to a person who removes client data', () => {
    expect(keys(['remove_client_data'])).toEqual(['forms'])
  })

  it('gives only the team to a person who manages staff', () => {
    expect(keys(['manage_staff'])).toEqual(['team'])
  })
})
