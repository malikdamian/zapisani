import { describe, expect, it } from 'vitest'

import type {
  AddOn,
  Booking,
  Me,
  ScheduleCalendar,
  Service,
  ServiceCategory,
  StaffMember,
} from '../../api/generated/model'
import {
  addRow,
  lastChanges,
  lastDay,
  sameAsLast,
  againRows,
  bookablePeople,
  canBook,
  changeRow,
  checkRequest,
  choosePerson,
  fromMinutes,
  moveRowUp,
  removeRow,
  rowServiceIds,
  type ServiceRow,
  toMinutes,
  visitSummary,
  worksBetween,
  endLabel,
  nameFromSearch,
  phoneFromSearch,
  serviceGroups,
  startsAt,
  timeOptions,
  freePerson,
  matchesTime,
  othersServices,
  missingFields,
  offeredReturn,
} from './visitForm'

const me = (permissions: Me['permissions'], staff_member: number | null = 2) =>
  ({ permissions, staff_member }) as Me

const category = (id: number, name: string, fields: Partial<ServiceCategory> = {}) =>
  ({ id, name, ...fields }) as ServiceCategory
const service = (id: number, categoryId: number, name: string, fields: Partial<Service> = {}) =>
  ({ id, category: categoryId, name, price: '100.00', ...fields }) as Service

describe('times', () => {
  it('come every 5 minutes', () => {
    const options = timeOptions()

    expect(options[0]).toEqual({ value: '00:00', label: '0:00' })
    expect(options[1].value).toBe('00:05')
    expect(options.find((option) => option.value === '20:00')?.label).toBe('20:00')
    expect(options.at(-1)?.label).toBe('23:55')
  })

  it('give the start as a moment and the end as a time', () => {
    expect(startsAt('2027-03-15', '09:30')).toBe('2027-03-15T08:30:00.000Z')
    expect(endLabel('2027-03-15', '09:30', 75)).toBe('10:45')
  })
})

describe('matchesTime', () => {
  const first = (typed: string) =>
    timeOptions().find((option) => matchesTime(option.label, typed))?.value

  it.each([
    ['9:00', '09:00'],
    ['09:00', '09:00'],
    ['17:45', '17:45'],
    ['1745', '17:45'],
    ['930', '09:30'],
    ['9.30', '09:30'],
    ['9', '09:00'],
    ['12', '12:00'],
    ['00:15', '00:15'],
    ['25', undefined],
  ])('%s and Enter choose %s', (typed, time) => {
    expect(first(typed)).toBe(time)
  })
})

describe('othersServices', () => {
  const services = [
    service(1, 1, 'Manicure'),
    service(2, 1, 'Pedicure'),
    service(3, 1, 'Pedicure stary', { is_archived: true }),
    service(4, 1, 'Nikt tego nie robi'),
  ]
  const people = [{ services: [1] }, { services: [1, 2, 3] }]

  it('are those that only other people do', () => {
    expect(othersServices(services, people, [1]).map((item) => item.id)).toEqual([2])
    expect(othersServices(services, people, undefined)).toEqual([])
  })
})

describe('serviceGroups', () => {
  const categories = [
    category(1, 'Manicure'),
    category(2, 'Pedicure'),
    category(3, 'Stare', { is_archived: true }),
  ]
  const services = [
    service(10, 1, 'Manicure hybrydowy'),
    service(11, 1, 'Uzupełnienie żelu'),
    service(20, 2, 'Pedicure leczniczy'),
    service(21, 2, 'Pedicure stary', { is_archived: true }),
    service(30, 3, 'Coś starego'),
  ]

  it('finds services by their name or their category, without Polish letters', () => {
    const byCategory = serviceGroups(categories, services, 'pedi')
    const byName = serviceGroups(categories, services, 'zel')

    expect(byCategory.map((group) => group.services.map((item) => item.id))).toEqual([[20]])
    expect(byName.map((group) => group.services.map((item) => item.id))).toEqual([[11]])
  })

  it('can keep only the services of one person', () => {
    const groups = serviceGroups(categories, services, '', [10, 20])

    expect(groups.map((group) => group.category.id)).toEqual([1, 2])
    expect(groups.flatMap((group) => group.services.map((item) => item.id))).toEqual([10, 20])
  })
})

describe('booking permissions', () => {
  const people = [
    { id: 3, position: 2 },
    { id: 2, position: 1 },
    { id: 4, position: 0, is_active: false },
  ] as StaffMember[]

  it('lets everyone with a booking flag open the form', () => {
    expect(canBook(me(['manage_own_bookings']))).toBe(true)
    expect(canBook(me(['manage_clients']))).toBe(false)
  })

  it('offers everyone to those who manage all visits, otherwise only the own column', () => {
    expect(bookablePeople(people, me(['manage_all_bookings'])).map((p) => p.id)).toEqual([2, 3])
    expect(bookablePeople(people, me(['manage_own_bookings'])).map((p) => p.id)).toEqual([2])
    expect(bookablePeople(people, me(['manage_own_bookings'], null))).toEqual([])
    expect(bookablePeople(people, me([]))).toEqual([])
  })
})

const row = (time: string | null, minutes: number | null, fields: Partial<ServiceRow> = {}) =>
  ({
    key: 0,
    service: 10,
    person: 2,
    autoPerson: false,
    time,
    minutes,
    resource: null,
    price: '100.00',
    priceMax: null,
    ...fields,
  }) as ServiceRow
const times = (rows: ServiceRow[]) => rows.map((item) => item.time)

describe('checkRequest', () => {
  it('waits until every row has its service, person, time and length', () => {
    const rows = [row('10:00', 60), row('11:00', 90, { service: 11, person: 3 })]

    expect(checkRequest('2027-03-15', [rows[0], row(null, 90)])).toBeNull()
    expect(checkRequest('2027-03-15', rows)?.items).toEqual([
      {
        service: 10,
        staff_member: 2,
        starts_at: '2027-03-15T09:00:00.000Z',
        duration_minutes: 60,
        resource: null,
      },
      {
        service: 11,
        staff_member: 3,
        starts_at: '2027-03-15T10:00:00.000Z',
        duration_minutes: 90,
        resource: null,
      },
    ])
  })

  it('sends the add-ons and whether they make the visit longer', () => {
    const addOn = { addOn: 5, name: 'Lampa LED', price: '50.00', minutes: 10 }
    const short = { ...addOn, addOn: 6, minutes: 0 }
    const rows = [row('10:00', 70, { addOns: [addOn, short] }), row('12:00', 60, { addOns: [] })]

    expect(checkRequest('2027-03-15', rows)?.items.map((item) => item.add_ons)).toEqual([
      [
        { add_on: 5, without_time: false },
        { add_on: 6, without_time: true },
      ],
      // An empty list takes the add-ons off a visit that has them.
      [],
    ])
    expect(visitSummary(rows)?.price).toBe(
      (Number(visitSummary([row('10:00', 70), row('12:00', 60)])?.price) + 100).toFixed(2),
    )
  })
})

describe('service rows', () => {
  it('add a row that starts when the last one ends, with the same person', () => {
    const rows = addRow([row('09:00', 90)], 7)

    expect(rows[1]).toMatchObject({ key: 7, time: '10:30', person: 2, autoPerson: true })
    expect(rows[1].service).toBeNull()
  })

  it('move the rows that follow back to back, but keep a gap the user set', () => {
    const rows = [row('09:00', 60), row('10:00', 60), row('11:00', 30), row('12:00', 30)]

    expect(times(changeRow(rows, 0, { minutes: 90 }))).toEqual(['09:00', '10:30', '11:30', '12:00'])
    expect(times(changeRow(rows, 0, { time: '08:30' }))).toEqual([
      '08:30',
      '09:30',
      '10:30',
      '12:00',
    ])
    expect(times(changeRow(rows, 1, { time: '10:15' }))).toEqual([
      '09:00',
      '10:15',
      '11:15',
      '12:00',
    ])
  })

  it('leave a parallel row where it is', () => {
    const rows = [row('10:00', 60), row('10:00', 90, { person: 3 })]

    expect(times(changeRow(rows, 0, { minutes: 30 }))).toEqual(['10:00', '10:00'])
  })

  it('pull the following rows up when a row is removed, and keep the last one', () => {
    const rows = [row('09:00', 60), row('10:00', 30), row('10:30', 60)]

    expect(times(removeRow(rows, 0))).toEqual(['09:00', '09:30'])
    expect(removeRow([rows[0]], 0)).toHaveLength(1)
  })

  it('swap two rows back to back so they still follow each other', () => {
    const rows = [row('09:00', 60, { key: 1 }), row('10:00', 30, { key: 2 }), row('10:30', 60)]

    const moved = moveRowUp(rows, 1)

    expect(moved.map((item) => item.key)).toEqual([2, 1, 0])
    expect(times(moved)).toEqual(['09:00', '09:30', '10:30'])
    expect(times(moveRowUp([row('09:00', 60), row('15:00', 30)], 1))).toEqual(['09:00', '15:00'])
  })

  it('sum the visit from the first start to the last end', () => {
    const rows = [
      row('09:00', 90, { price: '140.00' }),
      row('10:30', 75, { price: '160.00', priceMax: '200.00' }),
    ]

    expect(visitSummary(rows)).toEqual({
      from: '9:00',
      to: '11:45',
      count: 2,
      price: '300.00',
      priceMax: '340.00',
    })
    expect(visitSummary([row('09:00', 60), row('10:00', null)])).toBeNull()
    expect(fromMinutes(24 * 60 + 30)).toBe('23:55')
    expect(toMinutes('10:15:00')).toBe(615)
  })

  it('start rows without a time when the one above ends', () => {
    const rows = [row(null, 60), row(null, 30), row(null, 15)]

    expect(times(changeRow(rows, 0, { time: '09:00' }))).toEqual(['09:00', '10:00', '10:30'])
  })

  it('keep the person at a new hour while she is free, else take the first free one', () => {
    const people = [
      { id: 1, services: [10] },
      { id: 2, services: [10] },
    ]
    const busy = [{ person: 1, from: 600, to: 660 }]
    const works = () => true

    expect(freePerson(10, 1, people, 660, 720, works, busy)).toBe(1)
    expect(freePerson(10, 1, people, 630, 690, works, busy)).toBe(2)
    expect(freePerson(10, 1, people, 630, 690, () => false, busy)).toBe(1)
  })

  it('choose the person above if she does the service, else the first free one who does', () => {
    const people = [
      { id: 1, services: [10] },
      { id: 2, services: [10, 11] },
      { id: 3, services: [11] },
    ]
    const works = () => true

    expect(choosePerson(11, 2, people, 600, 660, works, [])).toBe(2)
    expect(choosePerson(11, 1, people, 600, 660, works, [])).toBe(2)
    expect(choosePerson(11, 1, people, 600, 660, works, [{ person: 2, from: 630, to: 700 }])).toBe(
      3,
    )
    expect(choosePerson(11, 1, people, 600, 660, () => false, [])).toBe(2)
    expect(choosePerson(12, 1, people, 600, 660, works, [])).toBe(1)
  })
})

describe('worksBetween', () => {
  const schedule = {
    days: [],
    shifts: [{ staff_member: 2, date: '2027-03-15', start_time: '09:00:00', end_time: '17:00:00' }],
    absences: [],
  } as unknown as ScheduleCalendar

  it('needs a shift covering the whole service', () => {
    expect(worksBetween(schedule, 2, '2027-03-15', 540, 600)).toBe(true)
    expect(worksBetween(schedule, 2, '2027-03-15', 990, 1050)).toBe(false)
    expect(worksBetween(schedule, 3, '2027-03-15', 540, 600)).toBe(false)
  })
})

describe('a new client from the search', () => {
  it('takes the name or the phone that was typed', () => {
    expect(nameFromSearch('Anna Maria Nowak')).toEqual({
      first_name: 'Anna',
      last_name: 'Maria Nowak',
    })
    expect(nameFromSearch('601 234')).toEqual({ first_name: '', last_name: '' })
    expect(phoneFromSearch('601 234')).toBe('601 234')
    expect(phoneFromSearch('Nowak')).toBe('')
  })
})

describe('missingFields', () => {
  it('lists what the form still needs, in its order', () => {
    expect(
      missingFields({ client: false, service: true, person: true, time: false, minutes: true }),
    ).toEqual(['client', 'time'])
  })
})

describe('booking again', () => {
  const LAMP: AddOn = {
    id: 5,
    name: 'Lampa LED',
    price: '50.00',
    extra_minutes: 10,
    services: [1],
    position: 0,
  }
  const visit = {
    id: 7,
    items: [
      {
        service: 2,
        staff_member: 3,
        starts_at: '2027-01-12T11:00:00Z',
        duration_minutes: 30,
        resource: null,
        price: '50.00',
        add_ons: [],
      },
      {
        service: 1,
        staff_member: 2,
        starts_at: '2027-01-12T10:00:00Z',
        duration_minutes: 60,
        resource: 4,
        price: '90.00',
        price_max: '120.00',
        add_ons: [{ id: 1, add_on: 5, name: 'Lampa LED', price: '40.00', extra_minutes: 10 }],
      },
    ],
  } as unknown as Booking

  it('keeps the services, people, hours and resources at today prices', () => {
    const rows = againRows(visit, [service(1, 1, 'Manicure', { price: '100.00' })], [LAMP])

    expect(
      rows.map((row) => [row.service, row.person, row.time, row.minutes, row.resource]),
    ).toEqual([
      [1, 2, '11:00', 60, 4],
      [2, 3, '12:00', 30, null],
    ])
    expect(rows.map((row) => row.addOns)).toEqual([
      [{ addOn: 5, name: 'Lampa LED', price: '50.00', minutes: 10 }],
      [],
    ])
    expect(rows.map((row) => [row.price, row.priceMax])).toEqual([
      ['100.00', null],
      [null, null],
    ])
  })
})

describe('rowServiceIds', () => {
  const anna = { services: [1, 2] }

  it('lists only the services of the chosen person', () => {
    expect(rowServiceIds(anna, null, false)).toEqual([1, 2])
    expect(rowServiceIds(anna, 2, false)).toEqual([1, 2])
  })

  it('keeps the row service she does not do and lists all on request or without a person', () => {
    expect(rowServiceIds(anna, 7, false)).toEqual([1, 2, 7])
    expect(rowServiceIds(anna, null, true)).toBeUndefined()
    expect(rowServiceIds(undefined, null, false)).toBeUndefined()
  })
})

describe("the client's last visit with a service", () => {
  const last = {
    service: 1,
    staff_member: 2,
    starts_at: '2026-11-14T09:00:00Z',
    duration_minutes: 75,
    price: '200.00',
  }
  const row = {
    key: 0,
    service: 1,
    person: 2,
    autoPerson: false,
    time: '10:00',
    minutes: 60,
    resource: null,
    price: '150.00',
    priceMax: '250.00',
  }

  it('is saved only after it was chosen', () => {
    const [used] = changeRow([row], 0, lastChanges(row, last))

    expect(checkRequest('2027-03-15', [row])?.items[0]).not.toHaveProperty('price')
    expect(checkRequest('2027-03-15', [used])?.items[0]).toMatchObject({
      duration_minutes: 75,
      price: '200.00',
    })
    expect([sameAsLast(row, last), sameAsLast(used, last)]).toEqual([false, true])
  })

  it('leaves the time of ticked add-ons on top', () => {
    const lamp = { addOn: 5, name: 'Lampa LED', price: '50.00', minutes: 10 }
    const extended = { ...row, minutes: 70, addOns: [lamp] }
    const [used] = changeRow([extended], 0, lastChanges(extended, last))

    expect(used.minutes).toBe(85)
    expect(sameAsLast(used, last)).toBe(true)
  })

  it('names the year only when it is another one', () => {
    expect(lastDay(last, new Date('2026-12-22T10:00:00Z'))).toBe('14.11')
    expect(lastDay(last, new Date('2027-01-02T10:00:00Z'))).toBe('14.11.2026')
  })
})

it('offers the suggested day of the next visit until it has passed', () => {
  const visit = { suggested_return: { weeks: 3, day: '2027-01-13' } }

  expect(offeredReturn(visit, '2026-12-23')).toEqual({ weeks: 3, day: '2027-01-13' })
  expect(offeredReturn(visit, '2027-01-13')).toEqual({ weeks: 3, day: '2027-01-13' })
  expect(offeredReturn(visit, '2027-01-14')).toBeNull()
  expect(offeredReturn({ suggested_return: null }, '2026-12-23')).toBeNull()
})
