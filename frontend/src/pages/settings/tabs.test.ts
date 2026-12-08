import { describe, expect, it } from 'vitest'

import { visibleSettingsTabs } from './tabs'

describe('visibleSettingsTabs', () => {
  it('shows the team tab with manage_staff', () => {
    expect(visibleSettingsTabs(['manage_staff']).map(({ key }) => key)).toEqual(['team'])
  })

  it('shows no tab with manage_settings only', () => {
    expect(visibleSettingsTabs(['manage_settings'])).toEqual([])
  })
})
