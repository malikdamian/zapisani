import { describe, expect, it } from 'vitest'

import type { Booking } from '../../api/generated/model'
import { freshChanges, nextSince, versionOf } from './sync'

const booking = (id: number, version: number, updated = '2027-03-15T10:00:00Z') =>
  ({ id, version, updated_at: updated }) as Booking

describe('freshChanges', () => {
  it('counts a visit once per version', () => {
    const seen = new Map([[1, versionOf(booking(1, 2))]])

    expect(freshChanges(seen, [booking(1, 2), booking(2, 1)]).map((item) => item.id)).toEqual([2])
    expect(freshChanges(seen, [booking(1, 2), booking(2, 1)])).toEqual([])
    expect(freshChanges(seen, [booking(1, 3)]).map((item) => item.version)).toEqual([3])
  })

  it('counts a signed form, which does not change the version', () => {
    const seen = new Map([[1, versionOf(booking(1, 2))]])
    const signed = { ...booking(1, 2), form_state: 'signed' } as Booking

    expect(freshChanges(seen, [signed])).toEqual([signed])
    expect(freshChanges(seen, [signed])).toEqual([])
  })

  it('counts an online visit that somebody has opened', () => {
    const news = { ...booking(1, 1), is_online_news: true } as Booking
    const seen = new Map([[1, versionOf(news)]])

    expect(freshChanges(seen, [{ ...news, is_online_news: false }])).toHaveLength(1)
  })
})

describe('nextSince', () => {
  it('moves a little before the newest change, never back', () => {
    const changes = [booking(1, 1, '2027-03-15T10:00:00Z'), booking(2, 1, '2027-03-15T10:01:00Z')]

    expect(nextSince(changes, '2027-03-15T09:00:00.000Z')).toBe('2027-03-15T10:00:55.000Z')
    expect(nextSince(changes, '2027-03-15T11:00:00.000Z')).toBe('2027-03-15T11:00:00.000Z')
    expect(nextSince([], '2027-03-15T11:00:00.000Z')).toBe('2027-03-15T11:00:00.000Z')
  })
})
