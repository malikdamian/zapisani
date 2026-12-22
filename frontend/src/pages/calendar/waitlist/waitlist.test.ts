import { describe, expect, it } from 'vitest'

import type { WaitlistEntry } from '../../../api/generated/model'
import {
  daysWaiting,
  entryRequest,
  formProblems,
  hoursText,
  partOf,
  rangeText,
  shownEntries,
  startForm,
  weekdaysText,
} from './waitlist'

const TODAY = '2026-12-22'
const entry = (fields: Partial<WaitlistEntry> = {}) =>
  ({
    id: 1,
    client: 7,
    service: 3,
    duration_minutes: null,
    staff_members: [],
    date_from: '2026-12-22',
    date_to: '2027-01-19',
    weekdays: [],
    time_from: null,
    time_to: null,
    note: '',
    is_expired: false,
    created_at: '2026-12-13T09:00:00Z',
    ...fields,
  }) as WaitlistEntry

describe('the form', () => {
  it('waits four weeks for anyone, any day and hour, when only the client is known', () => {
    const form = startForm({ service: 3 }, TODAY)

    expect(entryRequest(form, 7)).toEqual({
      client: 7,
      service: 3,
      duration_minutes: null,
      staff_members: [],
      date_from: '2026-12-22',
      date_to: '2027-01-19',
      weekdays: [],
      time_from: null,
      time_to: null,
      note: '',
    })
  })

  it('takes over what the visit form knows', () => {
    const form = startForm({ service: 3, minutes: 90, person: 5 }, TODAY)

    expect(entryRequest({ ...form, part: 'afternoon' }, 7)).toMatchObject({
      duration_minutes: 90,
      staff_members: [5],
      time_from: '15:00',
      time_to: null,
    })
  })

  it('opens a saved entry as it was, with its own hours', () => {
    const saved = entry({ time_from: '09:00:00', time_to: '13:00:00', weekdays: [2, 3], note: 'x' })
    const form = startForm({ entry: saved }, '2027-01-05')

    expect(form.part).toBe('own')
    expect(entryRequest(form, 7)).toMatchObject({
      date_from: '2026-12-22',
      date_to: '2027-01-19',
      time_from: '09:00',
      time_to: '13:00',
      weekdays: [2, 3],
      note: 'x',
    })
    expect(partOf('', '12:00')).toBe('morning')
  })

  it('says what is missing or wrong', () => {
    const form = startForm({}, TODAY)

    expect(formProblems(form)).toEqual(['service'])
    expect(
      formProblems({ ...form, service: 3, part: 'own', timeFrom: '15:00', timeTo: '14:00' }),
    ).toEqual(['hours'])
    expect(formProblems({ ...form, service: 3, until: '2026-12-21' })).toEqual(['days'])
  })
})

describe('texts', () => {
  it('shortens days in a row and lists the others', () => {
    expect(weekdaysText([4, 0, 1, 2, 3])).toBe('pn–pt')
    expect(weekdaysText([2, 3])).toBe('śr, cz')
    expect(weekdaysText([0, 2, 4])).toBe('pn, śr, pt')
    expect(weekdaysText([])).toBeNull()
    expect(weekdaysText([0, 1, 2, 3, 4, 5, 6])).toBeNull()
  })

  it('names the hours', () => {
    expect(hoursText('09:00:00', '13:00:00')).toEqual({ kind: 'range', from: '9:00', to: '13:00' })
    expect(hoursText('15:00:00', null)).toEqual({ kind: 'after', time: '15:00' })
    expect(hoursText(null, '12:00:00')).toEqual({ kind: 'before', time: '12:00' })
    expect(hoursText(null, null)).toBeNull()
    expect(rangeText('2026-12-22', '2027-01-19')).toBe('22.12–19.01')
  })

  it('counts the days of the salon, not of UTC', () => {
    expect(daysWaiting(entry(), TODAY)).toBe(9)
    // 23:30 UTC is already the next day in Warsaw.
    expect(daysWaiting(entry({ created_at: '2026-12-21T23:30:00Z' }), TODAY)).toBe(0)
  })
})

describe('shownEntries', () => {
  it('keeps entries for anyone when a person is chosen', () => {
    const all = [
      entry({ id: 1 }),
      entry({ id: 2, staff_members: [5] }),
      entry({ id: 3, staff_members: [6], service: 4 }),
      entry({ id: 4, is_expired: true }),
    ]
    const ids = (filters: Partial<Parameters<typeof shownEntries>[1]>) =>
      shownEntries(all, { expired: false, service: null, person: null, ...filters }).map(
        (item) => item.id,
      )

    expect(ids({})).toEqual([1, 2, 3])
    expect(ids({ person: 5 })).toEqual([1, 2])
    expect(ids({ service: 4 })).toEqual([3])
    expect(ids({ expired: true })).toEqual([4])
  })
})
