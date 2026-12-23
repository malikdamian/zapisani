import { describe, expect, it } from 'vitest'

import type { Booking, BookingItem, Me } from '../../api/generated/model'
import {
  asksScope,
  canDrag,
  keepHour,
  mayDropOn,
  type Move,
  movedItems,
  originalItems,
  previewClash,
} from './move'

const NOW = new Date('2027-03-14T12:00:00+01:00')
const at = (time: string) => `2027-03-15T${time}:00+01:00`

const item = (id: number, staff: number, from: string, to: string, minutes: number) =>
  ({
    id,
    service: id * 10,
    staff_member: staff,
    starts_at: at(from),
    ends_at: at(to),
    duration_minutes: minutes,
    resource: 7,
  }) as BookingItem

const visit = (items: BookingItem[], status: Booking['status'] = 'scheduled') =>
  ({ id: 1, status, items }) as unknown as Booking

const me = (permissions: Me['permissions'], staff_member: number | null = 2) =>
  ({ permissions, staff_member }) as Me

const manicure = item(1, 2, '10:00', '11:30', 90)
const pedicure = item(2, 3, '11:30', '13:00', 90)
const both = visit([pedicure, manicure])

const move = (fields: Partial<Move>): Move => ({
  booking: both,
  item: manicure,
  start: new Date(at('10:15')),
  end: new Date(at('11:45')),
  person: 2,
  resize: false,
  ...fields,
})

describe('who may drag', () => {
  it('lets only scheduled and confirmed visits move, for people who may change them', () => {
    const all = me(['manage_all_bookings'])
    const own = me(['manage_own_bookings'], 2)

    expect(canDrag(visit([manicure]), all, NOW)).toBe(true)
    expect(canDrag(visit([manicure], 'completed'), all, NOW)).toBe(false)
    expect(canDrag(visit([manicure]), own, NOW)).toBe(true)
    expect(canDrag(both, own, NOW)).toBe(false)
    expect(mayDropOn(own, 3)).toBe(false)
    expect(mayDropOn(all, 3)).toBe(true)
  })
})

describe('moving a visit with several services', () => {
  it('asks only for a plain move in time', () => {
    expect(asksScope(move({}))).toBe(true)
    expect(asksScope(move({ person: 4 }))).toBe(false)
    expect(asksScope(move({ resize: true }))).toBe(false)
    expect(asksScope(move({ booking: visit([manicure]) }))).toBe(false)
  })

  it('moves the whole visit with its gaps, or only the dragged service', () => {
    const whole = movedItems(move({}), 'visit')
    const one = movedItems(move({}), 'item')

    expect(whole.map((part) => [part.staff_member, part.starts_at, part.resource])).toEqual([
      [2, new Date(at('10:15')).toISOString(), null],
      [3, new Date(at('11:45')).toISOString(), null],
    ])
    expect(one[1]).toMatchObject({ starts_at: at('11:30'), resource: 7 })
  })

  it('gives a resized service its new length and another person only that service', () => {
    const resized = movedItems(
      move({ start: new Date(at('10:00')), end: new Date(at('12:00')), resize: true }),
      'item',
    )
    const moved = movedItems(move({ person: 4 }), 'item')

    expect(resized[0].duration_minutes).toBe(120)
    expect(moved.map((part) => part.staff_member)).toEqual([4, 3])
  })

  it('keeps the visit as it was for undo', () => {
    expect(originalItems(both).map((part) => part.starts_at)).toEqual([at('10:00'), at('11:30')])
  })
})

describe('keepHour', () => {
  const moment = (day: string, time: string) => new Date(`2027-03-${day}T${time}:00+01:00`)
  const times = (moved: Move) => [moved.start, moved.end]

  it('keeps the hour of a tile dragged straight to another person or day', () => {
    const person = move({ person: 4, start: moment('15', '09:55'), end: moment('15', '11:25') })
    const day = move({ start: moment('17', '10:05'), end: moment('17', '11:35') })

    expect(times(keepHour(person))).toEqual([moment('15', '10:00'), moment('15', '11:30')])
    expect(times(keepHour(day))).toEqual([moment('17', '10:00'), moment('17', '11:30')])
  })

  it('keeps the clock time across the change to summer time', () => {
    const sunday = move({
      start: new Date('2027-03-28T09:55:00+02:00'),
      end: new Date('2027-03-28T11:25:00+02:00'),
    })

    expect(keepHour(sunday).start).toEqual(new Date('2027-03-28T10:00:00+02:00'))
  })

  it('leaves a real change of the hour, a step in the same column and a new length', () => {
    const further = move({ person: 4, start: moment('15', '09:50'), end: moment('15', '11:20') })
    const step = move({ start: moment('15', '09:55'), end: moment('15', '11:25') })
    const longer = move({ person: 4, start: moment('15', '09:55'), resize: true })

    expect(keepHour(further)).toBe(further)
    expect(keepHour(step)).toBe(step)
    expect(keepHour(longer)).toBe(longer)
  })
})

describe('the drag preview', () => {
  const other = visit([item(9, 3, '12:00', '13:00', 60)])
  const events = [
    { booking: both, item: pedicure },
    { booking: { ...other, id: 2 }, item: other.items[0] },
  ]

  it('is red where the person has another active visit', () => {
    expect(previewClash(events, 1, 3, new Date(at('12:30')), new Date(at('13:30')))).toBe(true)
    expect(previewClash(events, 1, 3, new Date(at('13:00')), new Date(at('14:00')))).toBe(false)
    expect(previewClash(events, 2, 3, new Date(at('12:30')), new Date(at('13:30')))).toBe(true)
    expect(previewClash(events, 1, 2, new Date(at('12:30')), new Date(at('13:30')))).toBe(false)
  })
})
