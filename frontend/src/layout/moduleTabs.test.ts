import { describe, expect, it } from 'vitest'

import { visibleTabs } from './moduleTabs'

const tabs = {
  first: { path: '/module/first', anyOf: ['manage_staff' as const] },
  second: { path: '/module/second' },
}

describe('visibleTabs', () => {
  it('keeps the order and hides tabs without permission', () => {
    expect(visibleTabs(tabs, ['manage_staff']).map(({ key }) => key)).toEqual(['first', 'second'])
    expect(visibleTabs(tabs, []).map(({ key }) => key)).toEqual(['second'])
  })
})
