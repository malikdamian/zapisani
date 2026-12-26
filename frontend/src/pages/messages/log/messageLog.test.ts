import dayjs from 'dayjs'
import { describe, expect, it } from 'vitest'

import { nearDay, rangeDates, rowActions } from './messageLog'

const today = dayjs('2026-12-21T10:00:00')

describe('rangeDates', () => {
  it('is today, today and tomorrow, or the whole month', () => {
    expect(rangeDates('today', today)).toEqual({ date_from: '2026-12-21', date_to: '2026-12-21' })
    expect(rangeDates('two', today)).toEqual({ date_from: '2026-12-21', date_to: '2026-12-22' })
    expect(rangeDates('month', today)).toEqual({ date_from: '2026-12-01', date_to: '2026-12-31' })
  })

  it('crosses the end of the year', () => {
    expect(rangeDates('two', dayjs('2026-12-31'))).toEqual({
      date_from: '2026-12-31',
      date_to: '2027-01-01',
    })
  })
})

describe('rowActions', () => {
  it('offers cancel and send now for a planned message and resend for a failed one', () => {
    expect(rowActions('scheduled', 'reminder')).toEqual(['cancel', 'sendNow'])
    expect(rowActions('failed', 'reminder')).toEqual(['resend'])
    expect(rowActions('sent', 'reminder')).toEqual([])
    expect(rowActions('sending', 'reminder')).toEqual([])
    expect(rowActions('skipped', 'reminder')).toEqual([])
  })

  it('never sends a booking code again', () => {
    expect(rowActions('failed', 'phone_code')).toEqual([])
  })
})

describe('nearDay', () => {
  it('names yesterday, today and tomorrow', () => {
    expect(nearDay(dayjs('2026-12-20T23:59:00'), today)).toBe('yesterday')
    expect(nearDay(dayjs('2026-12-21T00:00:00'), today)).toBe('today')
    expect(nearDay(dayjs('2026-12-22T08:00:00'), today)).toBe('tomorrow')
    expect(nearDay(dayjs('2026-12-23T08:00:00'), today)).toBeNull()
  })
})
