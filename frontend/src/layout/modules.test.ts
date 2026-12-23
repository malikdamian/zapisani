import { describe, expect, it } from 'vitest'

import { PermissionEnum } from '../api/generated/model'
import {
  activeMenuItem,
  hasAllPermissions,
  menuGroups,
  needsMenu,
  startPath,
  visibleModules,
} from './modules'

const keys = (permissions: PermissionEnum[]) => visibleModules(permissions).map(({ key }) => key)

describe('visibleModules', () => {
  it('shows every module to a person with all permissions', () => {
    expect(keys(Object.values(PermissionEnum))).toHaveLength(11)
  })

  it('leaves staff only the calendar by default', () => {
    expect(keys([])).toEqual(['calendar'])
    expect(keys(['view_own_earnings'])).toEqual(['calendar'])
  })

  it.each<PermissionEnum>(['edit_own_schedule', 'view_all_schedules', 'manage_staff'])(
    'opens the team module with %s',
    (permission) => {
      expect(keys([permission])).toContain('staff')
    },
  )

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

  it('keeps Finanse and Kasa apart', () => {
    expect(keys(['view_finance'])).toContain('finance')
    expect(keys(['view_finance'])).not.toContain('cashDesk')
    expect(keys(['cash_desk'])).toContain('cashDesk')
    expect(keys(['cash_desk'])).not.toContain('finance')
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

describe('menuGroups', () => {
  const menu = (permissions: PermissionEnum[]) =>
    Object.fromEntries(
      menuGroups(permissions).map((group) => [group.key, group.items.map(({ key }) => key)]),
    )

  it('puts the daily things first for a person with all permissions', () => {
    expect(menu(Object.values(PermissionEnum))).toEqual({
      daily: ['calendar', 'clients', 'cashDesk', 'vouchers'],
      salon: ['services', 'staff', 'messages'],
      money: ['finance', 'payroll', 'reports'],
      settings: ['settings'],
    })
  })

  it('gives staff no menu until they can open a second page', () => {
    expect(menu([])).toEqual({ daily: ['calendar'] })
    expect(needsMenu([])).toBe(false)
    expect(needsMenu(['edit_own_schedule'])).toBe(true)
    expect(needsMenu(Object.values(PermissionEnum))).toBe(true)
  })

  it('gives "Mój grafik" instead of the team to who edits only her own schedule', () => {
    expect(menu(['edit_own_schedule', 'manage_own_bookings', 'close_visits'])).toEqual({
      daily: ['calendar'],
      salon: ['services', 'mySchedule'],
    })
  })

  it('gives the front desk Kasa instead of Finanse, and no empty groups', () => {
    expect(menu(['cash_desk', 'view_all_bookings', 'view_all_schedules'])).toEqual({
      daily: ['calendar', 'clients', 'cashDesk', 'vouchers'],
      salon: ['services', 'staff'],
    })
  })

  it('shows Kasa only with cash_desk, and messages only to those who manage them', () => {
    expect(menu(['view_finance']).daily).toEqual(['calendar', 'vouchers'])
    expect(menu(['manage_messaging']).salon).toContain('messages')
    expect(menu(['manage_clients'])).toEqual({ daily: ['calendar', 'clients'] })
  })

  it('marks the item of the page', () => {
    const groups = menuGroups(Object.values(PermissionEnum))

    expect(activeMenuItem(groups, '/cash-desk')).toBe('cashDesk')
    expect(activeMenuItem(groups, '/finance/revenue')).toBe('finance')
    expect(activeMenuItem(groups, '/services/stations')).toBe('services')
    expect(activeMenuItem(groups, '/my-earnings')).toBeUndefined()
  })
})
