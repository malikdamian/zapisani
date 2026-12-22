import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { Booking, Service, WaitlistEntry } from '../../../api/generated/model'
import { waitlistMatchesList } from '../../../api/generated/waitlist/waitlist'
import { countWaiting, draftAfterCancelling, freedTimes, visitDraft } from './freed'

vi.mock('../../../api/generated/waitlist/waitlist', () => ({ waitlistMatchesList: vi.fn() }))

const at = (time: string) => `2026-12-23T${time}:00.000Z`
const item = (staff_member: number, from: string, to: string) => ({
  staff_member,
  starts_at: at(from),
  ends_at: at(to),
})
const visit = (...items: ReturnType<typeof item>[]) => ({ items })

describe('freedTimes', () => {
  it('is the whole time of a cancelled visit', () => {
    expect(freedTimes(visit(item(5, '14:00', '15:30')))).toEqual([
      { person: 5, start: at('14:00'), end: at('15:30') },
    ])
  })

  it('joins services back to back and keeps people and gaps apart', () => {
    const cancelled = visit(
      item(5, '10:00', '11:00'),
      item(6, '11:00', '11:30'),
      item(5, '11:00', '12:00'),
      item(5, '14:00', '15:00'),
    )

    expect(freedTimes(cancelled)).toEqual([
      { person: 5, start: at('10:00'), end: at('12:00') },
      { person: 5, start: at('14:00'), end: at('15:00') },
      { person: 6, start: at('11:00'), end: at('11:30') },
    ])
  })

  it('leaves out the time a moved visit still takes', () => {
    const before = visit(item(5, '10:00', '11:00'))

    expect(freedTimes(before, visit(item(5, '10:30', '11:30')))).toEqual([
      { person: 5, start: at('10:00'), end: at('10:30') },
    ])
    expect(freedTimes(before, visit(item(6, '10:00', '11:00')))).toEqual([
      { person: 5, start: at('10:00'), end: at('11:00') },
    ])
  })

  it('is empty when the edit did not free any time', () => {
    const before = visit(item(5, '10:00', '11:00'))

    expect(freedTimes(before, visit(item(5, '10:00', '11:30')))).toEqual([])
  })
})

describe('countWaiting', () => {
  const list = vi.mocked(waitlistMatchesList)
  const match = (id: number) => ({ entry: { id } }) as Awaited<ReturnType<typeof list>>[number]
  const times = [
    { person: 5, start: at('10:00'), end: at('11:00') },
    { person: 6, start: at('11:00'), end: at('12:00') },
  ]
  beforeEach(() => {
    list.mockReset()
  })

  it('counts a client who fits two of the times once', async () => {
    list.mockResolvedValueOnce([match(1), match(2)]).mockResolvedValueOnce([match(2)])

    expect(await countWaiting(times)).toBe(2)
    expect(list).toHaveBeenCalledWith({
      staff_member: 5,
      starts_at: at('10:00'),
      ends_at: at('11:00'),
    })
  })

  it('is 0 when the search fails', async () => {
    list.mockRejectedValue(new Error('offline'))

    expect(await countWaiting(times)).toBe(0)
  })
})

describe('the forms filled in', () => {
  it('books the entry for the offered time and person', () => {
    const entry = { id: 9, client: 7, client_info: { id: 7 }, service: 3 } as WaitlistEntry

    expect(visitDraft(entry, { staff_member: 5, starts_at: at('14:00') })).toEqual({
      client: { id: 7 },
      staffMember: 5,
      start: new Date(at('14:00')),
      waiting: entry,
    })
  })

  it('puts the client of a cancelled visit back with her first service', () => {
    const booking = {
      client_info: { id: 7 },
      items: [
        { id: 2, service: 4, duration_minutes: 30, ...item(6, '11:00', '11:30') },
        { id: 1, service: 3, duration_minutes: 90, ...item(5, '10:00', '11:00') },
      ],
    } as unknown as Booking
    const service = (duration_minutes: number) => [{ id: 3, duration_minutes }] as Service[]

    expect(draftAfterCancelling(booking, service(60))).toEqual({
      client: { id: 7 },
      service: 3,
      minutes: 90,
      person: 5,
    })
    expect(draftAfterCancelling(booking, service(90)).minutes).toBeNull()
  })
})
