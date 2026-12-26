import { describe, expect, it } from 'vitest'

import type { OnlineBookingSettings } from '../../../api/generated/model'
import { changedFields, draftOf, LIMITS, logoProblem, MAX_LOGO_SIZE } from './online'

const saved: OnlineBookingSettings = {
  is_enabled: false,
  min_notice_hours: 3,
  max_days_ahead: 60,
  cancel_limit_hours: 24,
  max_open_visits: 2,
  same_service_days: 7,
  daily_sms_codes: 50,
  color: '#96475A',
  welcome_text: '',
  privacy_notice: '',
  terms: '',
  page_url: 'http://umow.test/salon',
  missing: ['terms'],
  logo_version: '',
}

describe('the draft of the settings', () => {
  it('sends only the changed fields', () => {
    const draft = draftOf(saved)

    expect(changedFields(saved, draft)).toEqual({})
    expect(changedFields(saved, { ...draft, terms: 'Regulamin', max_days_ahead: 60 })).toEqual({
      terms: 'Regulamin',
    })
  })

  it('stays the same when the switch or the logo is saved, so typed texts are not lost', () => {
    const later = { ...saved, is_enabled: true, logo_version: 'abc', missing: [] }

    expect(draftOf(later)).toEqual(draftOf(saved))
  })

  it('has every limit', () => {
    const texts = ['color', 'welcome_text', 'privacy_notice', 'terms']
    const limits = Object.keys(draftOf(saved)).filter((field) => !texts.includes(field))

    expect(LIMITS.map(({ field }) => field)).toEqual(limits)
  })
})

describe('logoProblem', () => {
  it('refuses other types and large files before the upload', () => {
    expect(logoProblem({ size: 10, type: 'image/png' })).toBeNull()
    expect(logoProblem({ size: 10, type: '' })).toBeNull()
    expect(logoProblem({ size: 10, type: 'image/svg+xml' })).toBe('wrongType')
    expect(logoProblem({ size: MAX_LOGO_SIZE + 1, type: 'image/png' })).toBe('tooBig')
  })
})
