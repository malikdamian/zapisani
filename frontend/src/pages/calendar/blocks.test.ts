import type { TFunction } from 'i18next'
import { describe, expect, it } from 'vitest'

import type { BlockOccurrence, Me, ScheduleCalendar } from '../../api/generated/model'
import i18n from '../../i18n'
import {
  blockCovers,
  blockEvents,
  blockPeople,
  fromRule,
  isLastOf,
  mayChangeBlock,
  NO_REPEAT,
  nthOf,
  repeatFor,
  repeatText,
  toRule,
} from './blocks'

const t = i18n.t.bind(i18n) as TFunction
// The last Monday of March 2027, and a Wednesday in its second week.
const LAST_MONDAY = '2027-03-29'
const WEDNESDAY = '2027-03-10'

const occurrence = (fields: Partial<BlockOccurrence> = {}): BlockOccurrence => ({
  block: 1,
  original_start: '2027-03-29T07:00:00Z',
  starts_at: '2027-03-29T07:00:00Z',
  ends_at: '2027-03-29T08:00:00Z',
  all_day: false,
  title: 'Zebranie zespołu',
  note: '',
  kind: 2,
  color: '#9AA7B8',
  whole_team: true,
  staff_members: [],
  rrule: 'FREQ=MONTHLY;BYDAY=-1MO',
  moved: false,
  ...fields,
})

const schedule = (blocks: BlockOccurrence[]): ScheduleCalendar => ({
  days: [],
  shifts: [{ staff_member: 1, date: LAST_MONDAY, start_time: '09:00:00', end_time: '17:00:00' }],
  absences: [],
  blocks,
  changed_blocks: [],
})

describe('repeat rules', () => {
  it('builds the RRULE subset of ADR 010 from the form', () => {
    const monthly = { ...NO_REPEAT, freq: 'monthly' as const }

    expect(toRule(NO_REPEAT, LAST_MONDAY)).toBe('')
    expect(toRule({ ...NO_REPEAT, freq: 'daily', until: '2027-12-31' }, LAST_MONDAY)).toBe(
      'FREQ=DAILY;UNTIL=20271231',
    )
    expect(toRule({ ...NO_REPEAT, freq: 'weekly', weekdays: ['TH', 'MO'] }, LAST_MONDAY)).toBe(
      'FREQ=WEEKLY;BYDAY=MO,TH',
    )
    expect(toRule({ ...monthly, monthly: 'last' }, LAST_MONDAY)).toBe('FREQ=MONTHLY;BYDAY=-1MO')
    expect(toRule({ ...monthly, monthly: 'nth' }, WEDNESDAY)).toBe('FREQ=MONTHLY;BYDAY=2WE')
    expect(toRule({ ...monthly, monthly: 'day' }, WEDNESDAY)).toBe('FREQ=MONTHLY;BYMONTHDAY=10')
  })

  it('reads a stored rule back into the form', () => {
    expect(fromRule('FREQ=MONTHLY;BYDAY=-1MO;UNTIL=20271231')).toEqual({
      freq: 'monthly',
      weekdays: [],
      monthly: 'last',
      until: '2027-12-31',
    })
    expect(fromRule('FREQ=WEEKLY;BYDAY=MO,TH').weekdays).toEqual(['MO', 'TH'])
    expect(fromRule('')).toEqual(NO_REPEAT)
  })

  it('knows the weekday position and starts a weekly repeat on the block day', () => {
    expect([nthOf(LAST_MONDAY), isLastOf(LAST_MONDAY), isLastOf(WEDNESDAY)]).toEqual([
      5,
      true,
      false,
    ])
    expect(repeatFor('weekly', WEDNESDAY, NO_REPEAT).weekdays).toEqual(['WE'])
  })

  it('says the repeat in Polish', () => {
    expect(repeatText(t, 'FREQ=MONTHLY;BYDAY=-1MO')).toBe('co miesiąc w ostatni poniedziałek')
    expect(repeatText(t, 'FREQ=MONTHLY;BYDAY=-1WE')).toBe('co miesiąc w ostatnią środę')
    expect(repeatText(t, 'FREQ=WEEKLY;BYDAY=MO,TH;UNTIL=20271231')).toBe(
      'co tydzień: pn, cz, do 31 grudnia 2027',
    )
    expect(repeatText(t, '')).toBe('jednorazowo')
  })
})

describe('block tiles', () => {
  it('puts a team block in every column and a daily break only on working days', () => {
    const daily = occurrence({ rrule: 'FREQ=DAILY', whole_team: false, staff_members: [1, 2] })

    expect(blockEvents(schedule([occurrence()]), [1, 2]).map((event) => event.resourceId)).toEqual([
      1, 2,
    ])
    expect(blockCovers(daily, 1, schedule([daily]))).toBe(true)
    expect(blockCovers(daily, 2, schedule([daily]))).toBe(false)
    expect(blockCovers(occurrence({ whole_team: false, staff_members: [2] }), 1, undefined)).toBe(
      false,
    )
  })

  it('stretches an all-day block over the grid', () => {
    const allDay = occurrence({
      all_day: true,
      starts_at: '2027-03-28T22:00:00Z',
      ends_at: '2027-03-29T22:00:00Z',
    })
    const [event] = blockEvents(schedule([allDay]), [1], {
      min: new Date(2027, 2, 29, 8),
      max: new Date(2027, 2, 29, 19),
    })

    expect([event.start.getHours(), event.end.getHours()]).toEqual([8, 19])
  })
})

describe('who may add and change blocks', () => {
  const me = (permissions: Me['permissions'], staff_member: number | null = 1) =>
    ({ permissions, staff_member }) as Me

  it('follows the schedule flags', () => {
    const own = me(['edit_own_schedule'])

    expect(blockPeople(me(['edit_all_schedules']))).toBe('all')
    expect(blockPeople(own)).toBe('own')
    expect(blockPeople(me(['edit_own_schedule'], null))).toBe('none')
    expect(blockPeople(me([]))).toBe('none')
    expect(mayChangeBlock({ whole_team: false, staff_members: [1] }, own)).toBe(true)
    expect(mayChangeBlock({ whole_team: true, staff_members: [] }, own)).toBe(false)
    expect(mayChangeBlock({ whole_team: false, staff_members: [1, 2] }, own)).toBe(false)
  })
})
