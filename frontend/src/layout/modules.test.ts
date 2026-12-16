import { describe, expect, it } from 'vitest'

import { PermissionEnum } from '../api/generated/model'
import { hasAllPermissions, menuModules, startPath, visibleModules } from './modules'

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

  it('shows pay only with both finance and earnings', () => {
    expect(keys(['view_finance'])).not.toContain('payroll')
    expect(keys(['view_all_earnings'])).not.toContain('payroll')
    expect(keys(['view_finance', 'view_all_earnings'])).toContain('payroll')
  })

  it.each<PermissionEnum>(['view_finance', 'cash_desk'])('shows finance with %s', (permission) => {
    expect(keys([permission])).toContain('finance')
  })
})

describe('startPath', () => {
  it('opens the calendar, which everyone may use', () => {
    expect(startPath(Object.values(PermissionEnum))).toBe('/calendar')
    expect(startPath(['edit_own_schedule', 'cash_desk'])).toBe('/calendar')
    expect(startPath([])).toBe('/calendar')
  })
})

describe('hasAllPermissions', () => {
  it('needs every flag, and nothing when there are none', () => {
    expect(hasAllPermissions(['view_finance', 'view_all_earnings'], ['view_finance'])).toBe(true)
    expect(hasAllPermissions(['view_finance'], ['view_finance', 'view_all_earnings'])).toBe(false)
    expect(hasAllPermissions([], undefined)).toBe(true)
  })
})

describe('menuModules', () => {
  const soon = (permissions: PermissionEnum[]) =>
    menuModules(permissions).soon.map(({ key }) => key)

  it('puts the modules still to come after the usable ones', () => {
    const menu = menuModules(Object.values(PermissionEnum))

    expect(menu.ready.every((module) => module.ready)).toBe(true)
    expect(menu.soon.map(({ key }) => key)).toEqual(['messages'])
  })

  it('shows what is coming to reception but not to staff', () => {
    expect(soon(['cash_desk', 'manage_clients', 'manage_all_bookings'])).toEqual(['messages'])
    expect(soon(['cash_desk', 'manage_clients', 'manage_own_bookings'])).toEqual([])
  })
})
