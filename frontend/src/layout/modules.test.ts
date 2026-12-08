import { describe, expect, it } from 'vitest'

import { PermissionEnum } from '../api/generated/model'
import { hasAllPermissions, visibleModules } from './modules'

const keys = (permissions: PermissionEnum[]) => visibleModules(permissions).map(({ key }) => key)

describe('visibleModules', () => {
  it('shows every module to a person with all permissions', () => {
    expect(keys(Object.values(PermissionEnum))).toHaveLength(11)
  })

  it('hides finance and settings from staff by default', () => {
    const shown = keys(['edit_own_schedule'])

    expect(shown).not.toContain('finance')
    expect(shown).not.toContain('settings')
    expect(shown).toContain('calendar')
  })

  it.each<PermissionEnum>(['manage_settings', 'manage_staff'])(
    'shows settings with %s',
    (permission) => {
      expect(keys([permission])).toContain('settings')
    },
  )

  it('shows finance with view_finance', () => {
    expect(keys(['view_finance'])).toContain('finance')
  })
})

describe('hasAllPermissions', () => {
  it('needs every flag, and nothing when there are none', () => {
    expect(hasAllPermissions(['view_finance', 'view_all_earnings'], ['view_finance'])).toBe(true)
    expect(hasAllPermissions(['view_finance'], ['view_finance', 'view_all_earnings'])).toBe(false)
    expect(hasAllPermissions([], undefined)).toBe(true)
  })
})
