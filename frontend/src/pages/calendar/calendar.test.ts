import dayjs from 'dayjs'
import { describe, expect, it } from 'vitest'

import type { Booking, BookingSale, ScheduleCalendar, StaffMember } from '../../api/generated/model'
import { formatTime } from '../../lib/format'
import {
  dayAgenda,
  fromCalendarTime,
  itemPart,
  serviceList,
  visitEnd,
  visitItems,
  visitPeople,
  chargedPrice,
  visitPrice,
  visitStart,
  dayColumns,
  type CalendarPrefs,
  DEFAULT_PREFS,
  gridBounds,
  isAbsent,
  isOffTime,
  isStruckThrough,
  loadPrefs,
  matchesFilter,
  loadState,
  personDay,
  closedDayName,
  visitPath,
  phoneStatus,
  savePrefs,
  slotStart,
  shiftDate,
  viewRange,
  visitCount,
  toCalendarTime,
  visitEvents,
  type CalendarEvent,
  plainVisit,
  tileIcons,
  tileStyle,
  pickerName,
  startPerson,
} from './calendar'

const MONDAY = '2027-03-15'

const schedule: ScheduleCalendar = {
  days: [
    { date: MONDAY, opens_at: '08:00:00', closes_at: '19:00:00', closed_day: null },
    { date: '2027-03-16', opens_at: '09:00:00', closes_at: '20:00:00', closed_day: null },
    { date: '2027-03-17', opens_at: null, closes_at: null, closed_day: 'Remont' },
  ],
  shifts: [
    { staff_member: 1, date: MONDAY, start_time: '09:00:00', end_time: '13:00:00' },
    { staff_member: 1, date: MONDAY, start_time: '14:00:00', end_time: '17:30:00' },
    { staff_member: 2, date: MONDAY, start_time: '11:00:00', end_time: '19:00:00' },
  ],
  absences: [{ staff_member: 2, first_day: '2027-03-16', last_day: '2027-03-18', kind: null }],
  blocks: [],
  changed_blocks: [],
}

const person = (id: number, fields: Partial<StaffMember> = {}) =>
  ({ id, first_name: `P${id}`, position: id, ...fields }) as StaffMember

const booking = (id: number, status: Booking['status'], staff: number, minutes = 60) =>
  ({
    id,
    status,
    items: [
      {
        id: id * 10,
        staff_member: staff,
        starts_at: '2027-03-15T10:00:00+01:00',
        ends_at: '2027-03-15T11:00:00+01:00',
        duration_minutes: minutes,
      },
    ],
  }) as unknown as Booking

const at = (time: string, day = MONDAY) => new Date(`${day}T${time}`)

describe('prefs', () => {
  it('are kept per person and fall back to the defaults', () => {
    const storage = new Map<string, string>()
    const fake = {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => storage.set(key, value),
    } as unknown as Storage

    const prefs: CalendarPrefs = {
      view: 'month',
      filter: 'active',
      hidden: [2, 5],
      person: 3,
      monthPerson: 4,
      sidePanel: true,
    }
    savePrefs(7, prefs, fake)

    expect(loadPrefs(7, fake)).toEqual(prefs)
    expect(loadPrefs(8, fake)).toEqual(DEFAULT_PREFS)
    storage.set('zapisani.calendar.9', '{"view":"year","filter":"x"}')
    expect(loadPrefs(9, fake)).toEqual(DEFAULT_PREFS)
  })

  it('move the old default filter to "Wszystkie" once', () => {
    const storage = new Map([['zapisani.calendar.7', '{"view":"week","filter":"active"}']])
    const fake = {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => storage.set(key, value),
    } as unknown as Storage

    const moved = loadPrefs(7, fake)
    savePrefs(7, { ...moved, filter: 'active' }, fake)

    expect(moved).toMatchObject({ view: 'week', filter: 'all', hidden: [] })
    expect(loadPrefs(7, fake).filter).toBe('active')
    expect(DEFAULT_PREFS.filter).toBe('all')
  })
})

describe('the month column', () => {
  it('is hidden by default, also for people who never hid it, until they show it', () => {
    const storage = new Map([
      ['zapisani.calendar.7', '{"version":2,"filter":"active","sidePanel":true}'],
    ])
    const fake = {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => storage.set(key, value),
    } as unknown as Storage

    const moved = loadPrefs(7, fake)
    expect(moved).toMatchObject({ filter: 'active', sidePanel: false })
    savePrefs(7, { ...moved, sidePanel: true }, fake)
    expect(loadPrefs(7, fake).sidePanel).toBe(true)
  })
})

describe('slotStart', () => {
  const day = new Date(2027, 2, 15, 13, 40)
  const grid = [new Date(2027, 2, 15, 8), new Date(2027, 2, 15, 18)] as const

  it('is the quarter of an hour under the finger', () => {
    expect(slotStart(day, grid, 0)).toEqual(new Date(2027, 2, 15, 8))
    expect(slotStart(day, grid, 0.5)).toEqual(new Date(2027, 2, 15, 13))
    // 9:29 is still the quarter from 9:15.
    expect(slotStart(day, grid, 89 / 600)).toEqual(new Date(2027, 2, 15, 9, 15))
  })

  it('stays on the grid, also when the day ends at 23:59', () => {
    expect(slotStart(day, grid, 1)).toEqual(new Date(2027, 2, 15, 17, 45))
    const late = [new Date(2027, 2, 15, 20), new Date(2027, 2, 15, 23, 59)] as const
    expect(slotStart(day, late, 0.75)).toEqual(new Date(2027, 2, 15, 23))
  })

  it('keeps the clock time on the day summer time starts', () => {
    const sunday = new Date(2027, 2, 28)
    expect(slotStart(sunday, grid, 0.2)).toEqual(new Date(2027, 2, 28, 10))
  })
})

describe('matchesFilter', () => {
  const visit = (status: Booking['status'], form_state: Booking['form_state'] = null) => ({
    status,
    form_state,
  })

  it('finds the visits without a signed form', () => {
    const states = ['missing', 'waiting', 'needs_guardian', 'to_check', 'signed', null] as const
    expect(states.map((state) => matchesFilter(visit('confirmed', state), 'noForm'))).toEqual([
      true,
      true,
      true,
      false,
      false,
      false,
    ])
  })

  it('splits visits as the status filter of the mockup', () => {
    expect(matchesFilter(visit('completed'), 'active')).toBe(true)
    expect(matchesFilter(visit('no_show'), 'active')).toBe(false)
    expect(matchesFilter(visit('no_show'), 'cancelled')).toBe(true)
    expect(matchesFilter(visit('scheduled'), 'completed')).toBe(false)
    expect(matchesFilter(visit('deleted'), 'all')).toBe(false)
  })
})

describe('viewRange', () => {
  it('is the day, or the week from Monday to Sunday', () => {
    expect(viewRange(at('10:00'), 'day')).toEqual([MONDAY, MONDAY])
    expect(viewRange(at('10:00', '2027-03-21'), 'week')).toEqual([MONDAY, '2027-03-21'])
  })

  it('is the whole weeks of a month', () => {
    expect(viewRange(at('10:00', '2026-12-16'), 'month')).toEqual(['2026-11-30', '2027-01-03'])
    expect(viewRange(at('10:00', '2027-02-28'), 'month')).toEqual(['2027-02-01', '2027-02-28'])
    expect(viewRange(at('10:00', '2027-08-01'), 'month')).toEqual(['2027-07-26', '2027-09-05'])
  })
})

describe('shiftDate', () => {
  it('moves by a day, a week or a month', () => {
    const day = (date: Date) => dayjs(date).format('YYYY-MM-DD')

    expect(day(shiftDate(at('10:00'), 'day', 1))).toBe('2027-03-16')
    expect(day(shiftDate(at('10:00'), 'week', -1))).toBe('2027-03-08')
    expect(day(shiftDate(at('10:00', '2027-01-31'), 'month', 1))).toBe('2027-02-28')
  })
})

describe('gridBounds', () => {
  it('runs from the earliest opening to the latest closing', () => {
    const [min, max] = gridBounds(schedule, at('12:00'))

    expect([min.getHours(), max.getHours()]).toEqual([8, 20])
  })

  it('falls back to 8-19 when the salon is closed', () => {
    const [min, max] = gridBounds(
      { ...schedule, days: [schedule.days[2]], shifts: [] },
      at('12:00'),
    )

    expect([min.getHours(), max.getHours()]).toEqual([8, 19])
  })

  const hours = ([min, max]: [Date, Date]) => [
    `${min.getHours()}:${String(min.getMinutes()).padStart(2, '0')}`,
    `${max.getHours()}:${String(max.getMinutes()).padStart(2, '0')}`,
  ]
  const normalDay: ScheduleCalendar = { ...schedule, days: [schedule.days[0]], shifts: [] }

  it('grows for a visit after closing', () => {
    const late = { start: at('20:00'), end: at('22:00') }

    expect(hours(gridBounds(normalDay, at('12:00'), [late]))).toEqual(['8:00', '22:00'])
    expect(hours(gridBounds(normalDay, at('12:00'), []))).toEqual(['8:00', '19:00'])
  })

  it('grows for a shift or visit before opening, in whole hours', () => {
    const early = { ...normalDay, shifts: [{ ...schedule.shifts[0], start_time: '07:30:00' }] }
    const visit = { start: at('06:45'), end: at('07:30') }

    expect(hours(gridBounds(early, at('12:00')))).toEqual(['7:00', '19:00'])
    expect(hours(gridBounds(normalDay, at('12:00'), [visit]))).toEqual(['6:00', '19:00'])
  })

  it('rounds the opening hours out to whole hours', () => {
    const halfHours: ScheduleCalendar = {
      ...normalDay,
      days: [{ ...schedule.days[0], opens_at: '08:30:00', closes_at: '19:30:00' }],
    }

    expect(hours(gridBounds(halfHours, at('12:00')))).toEqual(['8:00', '20:00'])
  })

  it('ends at 23:59 for a visit until midnight', () => {
    const night = { start: at('22:00'), end: new Date('2027-03-16T00:00:00') }

    expect(hours(gridBounds(normalDay, at('12:00'), [night]))).toEqual(['8:00', '23:59'])
  })
})

describe('personDay', () => {
  it('lists the shifts, or nothing when she is absent', () => {
    expect(personDay(schedule, 1, MONDAY)).toEqual({
      hours: ['9:00–13:00', '14:00–17:30'],
      absent: false,
      kind: null,
    })
    expect(personDay(schedule, 2, '2027-03-17')).toEqual({ hours: [], absent: true, kind: null })
  })
})

describe('loadState', () => {
  const query = (changes: Partial<Parameters<typeof loadState>[0][number]> = {}) => ({
    isError: false,
    isPending: false,
    isPlaceholderData: false,
    fetchStatus: 'idle' as const,
    ...changes,
  })

  it('is ready only when everything is there', () => {
    expect(loadState([query(), query()])).toBe('ready')
    expect(loadState([query(), query({ isPending: true, fetchStatus: 'fetching' })])).toBe(
      'loading',
    )
  })

  it('fails when one request failed, also while others still load', () => {
    expect(loadState([query({ isPending: true }), query({ isError: true })])).toBe('failed')
  })

  it('fails offline, unless the days shown were loaded before', () => {
    const paused = { fetchStatus: 'paused' as const }
    expect(loadState([query({ ...paused, isPending: true })])).toBe('failed')
    expect(loadState([query({ ...paused, isPlaceholderData: true })])).toBe('failed')
    expect(loadState([query(paused)])).toBe('ready')
  })
})

describe('visitPath', () => {
  it('takes the day in the salon, not in UTC', () => {
    expect(visitPath(42, '2026-12-28T23:30:00Z')).toBe('/calendar?date=2026-12-29&visit=42')
  })
})

describe('phoneStatus', () => {
  it('says the salon is closed only on a day that really is', () => {
    expect(phoneStatus(schedule, 1, '2027-03-17')).toEqual({ kind: 'closed', name: 'Remont' })
    expect(phoneStatus(undefined, 1, MONDAY)).toBeNull()
    expect(phoneStatus(schedule, 1, '2027-03-18')).toBeNull()
  })

  it('names the shift, the time off or a day without work', () => {
    expect(phoneStatus(schedule, 1, MONDAY)).toEqual({
      kind: 'shift',
      hours: ['9:00–13:00', '14:00–17:30'],
    })
    expect(phoneStatus(schedule, 2, '2027-03-16')).toEqual({ kind: 'absent', absence: null })
    expect(phoneStatus(schedule, 1, '2027-03-16')).toEqual({ kind: 'notWorking' })
    expect(closedDayName(schedule, '2027-03-16')).toBeNull()
    expect(closedDayName(schedule, '2027-03-17')).toBe('Remont')
  })
})

describe('dayColumns', () => {
  const people = [person(2), person(1), person(3), person(4, { is_active: false })]

  it('shows everyone active in their order, also without a shift or a visit', () => {
    expect(dayColumns(people, []).map((column) => column.id)).toEqual([1, 2, 3])
  })

  it('leaves out the people the user hid', () => {
    expect(dayColumns(people, [2]).map((column) => column.id)).toEqual([1, 3])
  })
})

describe('isAbsent', () => {
  it('marks only the days of approved time off', () => {
    expect(isAbsent(schedule, 2, at('12:00', '2027-03-16'))).toBe(true)
    expect(isAbsent(schedule, 2, at('12:00'))).toBe(false)
    expect(isAbsent(schedule, undefined, at('12:00', '2027-03-16'))).toBe(false)
  })
})

describe('isOffTime', () => {
  it('shades closed days, absences, breaks and time outside shifts', () => {
    expect(isOffTime(schedule, 1, at('10:00'))).toBe(false)
    expect(isOffTime(schedule, 1, at('13:30'))).toBe(true)
    expect(isOffTime(schedule, 1, at('17:30'))).toBe(true)
    expect(isOffTime(schedule, 2, at('12:00', '2027-03-16'))).toBe(true)
    expect(isOffTime(schedule, undefined, at('12:00', '2027-03-17'))).toBe(true)
  })
})

describe('plainVisit', () => {
  it('hides the state of a visit that takes place, not that it was cancelled', () => {
    const shown = (status: Booking['status']) => plainVisit(booking(1, status, 1)).status
    expect(
      ['scheduled', 'confirmed', 'completed'].map((s) => shown(s as Booking['status'])),
    ).toEqual(['scheduled', 'scheduled', 'scheduled'])
    expect(shown('cancelled_client')).toBe('cancelled_client')
    expect(shown('no_show')).toBe('no_show')
  })
})

describe('visit status on the tile', () => {
  const event = (status: Booking['status']) =>
    ({ booking: booking(1, status, 1), color: '#ffd8a8' }) as unknown as CalendarEvent

  it('shows a no-show clearly red and a cancelled visit pale and struck through', () => {
    expect(tileStyle(event('no_show'))).toMatchObject({
      backgroundColor: 'var(--mantine-color-red-2)',
      opacity: 1,
    })
    expect(tileStyle(event('cancelled_client'))).toMatchObject({
      backgroundColor: 'var(--mantine-color-red-0)',
      opacity: 0.75,
    })
    expect(tileStyle(event('confirmed')).backgroundColor).toBe('#ffd8a8')
    expect(isStruckThrough('no_show')).toBe(false)
    expect(isStruckThrough('cancelled_salon')).toBe(true)
    expect(isStruckThrough('completed')).toBe(false)
  })
})

describe('visitEvents', () => {
  it('turns the services of the shown visits into tiles', () => {
    const bookings = [booking(1, 'scheduled', 1, 30), booking(2, 'cancelled_client', 2)]

    const events = visitEvents(bookings, 'active')

    expect(events).toHaveLength(1)
    expect(events[0]).toMatchObject({ id: 10, resourceId: 1, short: true })
    expect(events[0].end.getTime() - events[0].start.getTime()).toBe(60 * 60 * 1000)
    expect(visitEvents(bookings, 'all', 2).map((event) => event.id)).toEqual([20])
  })

  it('counts only the active visits of a person', () => {
    const bookings = [booking(1, 'scheduled', 1), booking(2, 'no_show', 1)]

    expect(visitCount(bookings, 1)).toBe(1)
  })
})

describe('dayAgenda', () => {
  const visit = (id: number, status: Booking['status'], from: string, to: string, staff = 1) =>
    ({
      id,
      status,
      items: [
        {
          id: id * 10,
          staff_member: staff,
          starts_at: `${MONDAY}T${from}:00+01:00`,
          ends_at: `${MONDAY}T${to}:00+01:00`,
          duration_minutes: 60,
        },
      ],
    }) as unknown as Booking

  const describeAgenda = (entries: ReturnType<typeof dayAgenda>) =>
    entries.map((entry) => [entry.kind, formatTime(entry.start), formatTime(entry.end)].join(' '))

  it('lists her visits and the free time between them within her shifts', () => {
    const bookings = [
      visit(1, 'scheduled', '10:00', '11:00'),
      visit(2, 'cancelled_client', '11:00', '12:00'),
      visit(3, 'confirmed', '12:50', '13:30'),
      visit(4, 'scheduled', '15:00', '16:00', 2),
    ]

    expect(describeAgenda(dayAgenda(schedule, bookings, 1, MONDAY))).toEqual([
      'free 09:00 10:00',
      'visit 10:00 11:00',
      'visit 11:00 12:00',
      'free 11:00 12:50',
      'visit 12:50 13:30',
      'free 14:00 17:30',
    ])
  })

  it('has no free time on an absence', () => {
    expect(dayAgenda(schedule, [], 2, '2027-03-16')).toEqual([])
  })
})

describe('pickerName', () => {
  const people = [
    { id: 1, first_name: 'Ania', last_name: 'Kowal' },
    { id: 2, first_name: 'Ola', last_name: 'Nowak' },
    { id: 3, first_name: 'Ania', last_name: 'Lis' },
  ]

  it('shows the first name, and the full name when first names repeat', () => {
    expect(pickerName(people[1], people)).toBe('Ola')
    expect(pickerName(people[0], people)).toBe('Ania Kowal')
  })
})

describe('startPerson', () => {
  const ids = [1, 2, 3]
  const owner = { staff_member: 1, permissions: ['manage_all_bookings' as const] }
  const staff = { staff_member: 2, permissions: [] }

  it('opens a staff member on her own day', () => {
    expect(startPerson(ids, staff, 3, () => false)).toBe(2)
  })

  it('opens others on someone working: the last chosen, themselves, then the first', () => {
    expect(startPerson(ids, owner, 3, (id) => id !== 1)).toBe(3)
    expect(startPerson(ids, owner, 1, (id) => id === 2)).toBe(2)
    expect(startPerson(ids, owner, null, (id) => id === 1)).toBe(1)
    expect(startPerson(ids, owner, 3, () => false)).toBe(3)
  })
})

describe('calendar time', () => {
  it('draws visits at the salon time whatever the device time zone', () => {
    const tile = toCalendarTime('2026-12-12T08:00:00Z')

    expect([tile.getDate(), tile.getHours(), tile.getMinutes()]).toEqual([12, 9, 0])
    expect(fromCalendarTime(tile).toISOString()).toBe('2026-12-12T08:00:00.000Z')
  })

  it('reads a clicked slot as the salon time', () => {
    expect(fromCalendarTime(new Date(2027, 6, 1, 10, 30)).toISOString()).toBe(
      '2027-07-01T08:30:00.000Z',
    )
  })
})

describe('a visit with several services', () => {
  const part = (
    id: number,
    service: number,
    staff: number,
    from: string,
    to: string,
    price = '100.00',
    price_max: string | null = null,
    extras: string[] = [],
  ) => ({
    id,
    service,
    staff_member: staff,
    starts_at: `2027-03-15T${from}:00+01:00`,
    ends_at: `2027-03-15T${to}:00+01:00`,
    price,
    price_max,
    add_ons: extras.map((price, index) => ({ id: index + 1, price })),
  })
  const visit = (items: ReturnType<typeof part>[]) => ({ items }) as unknown as Booking
  const names: Record<number, string> = {
    1: 'Manicure hybrydowy',
    2: 'Pedicure hybrydowy',
    3: 'RF twarz',
  }

  it('runs from its first start to its last end, also with parallel services', () => {
    const booking = visit([part(2, 2, 7, '10:00', '12:30'), part(1, 1, 5, '10:00', '11:30')])

    expect(visitItems(booking).map((item) => item.id)).toEqual([1, 2])
    expect(formatTime(visitStart(booking) ?? '')).toBe('10:00')
    expect(formatTime(visitEnd(booking) ?? '')).toBe('12:30')
    expect(visitStart(visit([]))).toBeUndefined()
  })

  it('numbers its tiles and lists its services and people once', () => {
    const booking = visit([
      part(2, 2, 7, '11:30', '13:00'),
      part(1, 1, 5, '10:00', '11:30'),
      part(3, 3, 5, '13:00', '14:00'),
    ])

    expect(itemPart(booking, { id: 2 })).toEqual({ index: 2, count: 3 })
    expect(itemPart(visit([part(1, 1, 5, '10:00', '11:00')]), { id: 1 })).toBeNull()
    expect(serviceList(booking, (id) => names[id])).toBe(
      'Manicure hybrydowy, pedicure hybrydowy, RF twarz',
    )
    expect(visitPeople(booking)).toEqual([5, 7])
  })

  it('sums its prices, as a range when a service has one', () => {
    expect(
      visitPrice(
        visit([
          part(1, 1, 5, '10:00', '11:30', '140.00'),
          part(2, 2, 7, '11:30', '13:00', '170.00'),
        ]),
      ),
    ).toEqual({ price: '310.00', priceMax: null })
    expect(
      visitPrice(
        visit([
          part(1, 1, 5, '10:00', '11:30', '140.00'),
          part(2, 2, 7, '11:30', '13:00', '150.00', '200.00'),
        ]),
      ),
    ).toEqual({ price: '290.00', priceMax: '340.00' })
  })

  it('adds the add-ons to both ends of the range', () => {
    const service = part(1, 1, 5, '10:00', '11:30', '150.00', '200.00', ['50.00', '20.00'])
    expect(visitPrice(visit([service]))).toEqual({ price: '220.00', priceMax: '270.00' })
  })

  it('takes the price charged for an add-on', () => {
    const service = part(1, 1, 5, '10:00', '11:30', '150.00', null, ['50.00'])
    const sale = {
      items: [{ booking_item: 1, price: '150.00' }],
      add_ons: [{ booking_add_on: 1, price: '0.00' }],
    } as unknown as BookingSale

    expect(visitPrice({ ...visit([service]), sale }).price).toBe('150.00')
  })

  it('is what the client paid once the visit is checked out', () => {
    const closed = visit([
      part(1, 1, 5, '10:00', '11:30', '140.00'),
      part(2, 2, 7, '11:30', '13:00', '180.00', '220.00'),
    ])
    const sale = {
      items: [{ booking_item: 2, price: '200.00' }],
      add_ons: [],
    } as unknown as BookingSale

    expect(visitPrice({ ...closed, sale })).toEqual({ price: '340.00', priceMax: null })
    expect(chargedPrice({ sale }, { id: 2 })).toBe('200.00')
    expect(chargedPrice({ sale: null }, { id: 2 })).toBeNull()
  })
})

describe('tileIcons', () => {
  const before = new Date('2027-03-15T08:00:00Z')
  const after = new Date('2027-03-15T10:30:00Z')
  const visit = (status: Booking['status'], fields: Partial<Booking> = {}) =>
    ({ ...booking(1, status, 1), client_info: { alert: '' }, ...fields }) as Booking

  it('marks a past visit that is not checked out', () => {
    expect(tileIcons(visit('scheduled'), before)).toEqual([])
    expect(tileIcons(visit('scheduled'), after)).toEqual(['overdue'])
    expect(tileIcons(visit('completed', { sale: { id: 1 } as Booking['sale'] }), after)).toEqual([
      'paid',
    ])
    expect(tileIcons(visit('no_show'), after)).toEqual([])
  })

  it('shows at most three, the most important first, and one on a short tile', () => {
    const busy = visit('confirmed', {
      first_visit: true,
      note: 'Dzwonić domofonem',
      client_info: { alert: 'Uczulenie' } as Booking['client_info'],
    })

    expect(tileIcons(busy, before)).toEqual(['alert', 'firstVisit', 'note'])
    expect(tileIcons(busy, after)).toEqual(['alert', 'overdue', 'firstVisit'])
    expect(tileIcons(busy, after, { short: true })).toEqual(['alert'])
  })

  it('marks a visit booked online, also a cancelled one', () => {
    const online = { source: 'online', note: 'Proszę o ciszę' } as const

    expect(tileIcons(visit('scheduled', online), before)).toEqual(['online', 'note'])
    expect(tileIcons(visit('cancelled_client', online), before)).toContain('online')
    expect(tileIcons(visit('scheduled', online), before, { details: false })).toEqual([])
  })

  it('always shows the state of the form, also without the details and on a short tile', () => {
    const busy = visit('confirmed', {
      form_state: 'signed',
      first_visit: true,
      note: 'Dzwonić domofonem',
      client_info: { alert: 'Uczulenie' } as Booking['client_info'],
    })

    expect(tileIcons(busy, before)).toEqual(['alert', 'firstVisit', 'note', 'formSigned'])
    expect(tileIcons({ ...busy, form_state: 'to_check' }, before, { short: true })).toEqual([
      'alert',
      'formToCheck',
    ])
    expect(tileIcons(busy, before, { details: false })).toEqual(['alert', 'formSigned'])
  })

  it('does not ask for a form before the day of the visit, only for a parent', () => {
    const dayBefore = new Date('2027-03-14T12:00:00Z')

    expect(tileIcons(visit('scheduled', { form_state: 'missing' }), dayBefore)).toEqual([])
    expect(tileIcons(visit('scheduled', { form_state: 'missing' }), before)).toEqual([
      'formMissing',
    ])
    expect(tileIcons(visit('scheduled', { form_state: 'needs_guardian' }), dayBefore)).toEqual([
      'formGuardian',
    ])
  })

  it('shows only the alert to a person without the details', () => {
    const visits = [
      visit('scheduled', { note: 'x', first_visit: true }),
      visit('confirmed'),
      visit('scheduled', { client_info: { alert: 'Lateks' } as Booking['client_info'] }),
    ]
    expect(visits.map((item) => tileIcons(item, after, { details: false }))).toEqual([
      [],
      [],
      ['alert'],
    ])
  })

  it('does not call a cancelled visit the first one', () => {
    expect(tileIcons(visit('cancelled_client', { first_visit: true }), before)).toEqual([])
  })
})
