import { describe, expect, it } from 'vitest'

import { schedule } from './schedule'

describe('schedule', () => {
  it('takes the payment day and date from the first payment', () => {
    expect(schedule({ frequency: 'yearly', first_due_date: '2027-03-10', end_date: null })).toEqual(
      { frequency: 'yearly', day: 10, date: '10 marca', until: null },
    )
    expect(
      schedule({ frequency: 'monthly', first_due_date: '2026-01-31', end_date: '2027-06-30' }),
    ).toMatchObject({ day: 31, until: '2027-06-30' })
  })
})
