import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest'

import type { ScheduleCalendar } from '../../api/generated/model'
import { calendarLocalizer, gridBounds } from './calendar'

// The bug of #170 shows only where the browser is not on UTC; CI runs on UTC.
beforeAll(() => {
  vi.stubEnv('TZ', 'Europe/Warsaw')
})
afterAll(() => {
  vi.unstubAllEnvs()
})

const opening = (day: string): ScheduleCalendar => ({
  days: [{ date: day, opens_at: '08:00:00', closes_at: '19:00:00', closed_day: null }],
  shifts: [],
  absences: [],
  blocks: [],
  changed_blocks: [],
})

describe('the grid hours', () => {
  it.each([
    ['winter', '2027-01-12'],
    ['summer', '2027-07-13'],
  ])('run 8:00-19:00 in %s time', (_, day) => {
    const date = new Date(`${day}T12:00:00`)
    const [min, max] = gridBounds(opening(day), date)

    const first = calendarLocalizer.merge(date, min) as Date
    const last = calendarLocalizer.merge(date, max) as Date

    expect([first.getHours(), first.getMinutes()]).toEqual([8, 0])
    expect([last.getHours(), last.getMinutes()]).toEqual([19, 0])
  })
})
