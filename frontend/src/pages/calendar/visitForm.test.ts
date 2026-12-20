import { describe, expect, it } from 'vitest'

import type { Me, Service, ServiceCategory, StaffMember } from '../../api/generated/model'
import {
  bookablePeople,
  canBook,
  checkRequest,
  endLabel,
  nameFromSearch,
  phoneFromSearch,
  serviceGroups,
  startsAt,
  timeOptions,
  defaultPerson,
  missingFields,
  nearestStarts,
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
  })
})

describe('checkRequest', () => {
  const choice = {
    service: service(10, 1, 'Manicure'),
    person: 2,
    day: '2027-03-15',
    time: '10:00',
    minutes: 60,
    resource: null,
  }

  it('waits until the service, person, time and length are chosen', () => {
    expect(checkRequest({ ...choice, time: null })).toBeNull()
    expect(checkRequest(choice)?.items[0]).toMatchObject({
      service: 10,
      staff_member: 2,
      duration_minutes: 60,
      resource: null,
    })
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

describe('defaultPerson', () => {
  const people = [{ id: 1 }, { id: 2 }, { id: 3 }]

  it('starts with the logged-in person when she works, else the first one working', () => {
    expect(defaultPerson(people, { staff_member: 2 }, (id) => id !== 1)).toBe(2)
    expect(defaultPerson(people, { staff_member: 1 }, (id) => id === 3)).toBe(3)
    expect(defaultPerson(people, { staff_member: null }, () => false)).toBeNull()
    expect(defaultPerson([{ id: 5 }], { staff_member: null }, () => false)).toBe(5)
  })
})

describe('missingFields', () => {
  it('lists what the form still needs, in its order', () => {
    expect(missingFields({ client: false, service: true, person: true, time: false })).toEqual([
      'client',
      'time',
    ])
  })
})

describe('nearestStarts', () => {
  it('keeps the next free starts in the salon time', () => {
    const now = new Date('2027-03-15T10:02:00+01:00')
    const starts = ['09:00', '10:00', '10:05', '10:10'].map((time) => `2027-03-15T${time}:00+01:00`)

    expect(nearestStarts(starts, now, 2)).toEqual(['10:05', '10:10'])
  })
})
