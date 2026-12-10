import { describe, expect, it } from 'vitest'

import { activeTab, visibleTabs } from './moduleTabs'

const tabs = {
  first: { path: '/module/first', anyOf: ['manage_staff' as const] },
  second: { path: '/module/second' },
  third: { path: '/module/third', allOf: ['view_finance' as const, 'view_all_earnings' as const] },
}

describe('visibleTabs', () => {
  it('keeps the order and hides tabs without permission', () => {
    expect(visibleTabs(tabs, ['manage_staff']).map(({ key }) => key)).toEqual(['first', 'second'])
    expect(visibleTabs(tabs, []).map(({ key }) => key)).toEqual(['second'])
  })

  it('shows a tab with allOf only when every flag is there', () => {
    const keys = (permissions: ('view_finance' | 'view_all_earnings')[]) =>
      visibleTabs(tabs, permissions).map(({ key }) => key)
    expect(keys(['view_finance'])).toEqual(['second'])
    expect(keys(['view_finance', 'view_all_earnings'])).toEqual(['second', 'third'])
  })
})

describe('activeTab', () => {
  it('finds the tab of the page and of its subpages', () => {
    const list = Object.values(tabs)
    expect(activeTab(list, '/module/second')).toBe(tabs.second)
    expect(activeTab(list, '/module/third/12')).toBe(tabs.third)
    expect(activeTab(list, '/other')).toBeUndefined()
  })
})
