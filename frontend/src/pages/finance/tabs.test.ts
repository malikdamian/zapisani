import { describe, expect, it } from 'vitest'

import { PermissionEnum } from '../../api/generated/model'
import { visibleTabs } from '../../layout/moduleTabs'
import { financeTabs } from './tabs'

const keys = (permissions: PermissionEnum[]) =>
  visibleTabs(financeTabs, permissions).map(({ key }) => key)

describe('financeTabs', () => {
  it('gives the front desk nothing: Kasa is a page of its own', () => {
    expect(keys(['edit_own_schedule', 'cash_desk'])).toEqual([])
  })

  it('gives the owner every tab', () => {
    expect(keys(Object.values(PermissionEnum))).toEqual(Object.keys(financeTabs))
  })

  it('hides the staff costs from someone who does not see earnings', () => {
    expect(keys(['view_finance'])).not.toContain('staffCosts')
  })
})
