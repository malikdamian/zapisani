import { describe, expect, it } from 'vitest'

import { nearestStart, placeRows, rowOffsets, spreadStarts, visitStarts } from './freeStarts'
import type { ServiceRow } from './visitForm'

const row = (time: string | null, minutes: number | null) => ({ time, minutes }) as ServiceRow
const at = (...times: string[]) => times.map((time) => `2027-03-15T${time}:00+01:00`)
const EARLY = new Date('2027-03-15T06:00:00+01:00')

describe('rowOffsets and placeRows', () => {
  it('keep the gaps, and put rows without a time one after another', () => {
    expect(rowOffsets([row('10:00', 60), row('11:30', 30)])).toEqual([0, 90])
    expect(rowOffsets([row(null, 60), row(null, 30), row(null, 15)])).toEqual([0, 60, 90])
    expect(
      placeRows([row('10:00', 60), row('11:30', 30)], '14:00').map((item) => item.time),
    ).toEqual(['14:00', '15:30'])
  })
})

describe('visitStarts', () => {
  it('needs every service of the visit to fit', () => {
    const slots = [
      { offset: 0, starts: at('09:00', '10:00', '11:00') },
      { offset: 60, starts: at('10:00', '12:00') },
    ]

    expect(visitStarts(slots, EARLY)).toEqual(['09:00', '11:00'])
  })

  it('leaves out the past, and is empty without services', () => {
    const slots = [{ offset: 0, starts: at('09:00', '10:00') }]

    expect(visitStarts(slots, new Date('2027-03-15T09:30:00+01:00'))).toEqual(['10:00'])
    expect(visitStarts([], EARLY)).toEqual([])
  })
})

describe('nearestStart', () => {
  it('is the free start closest to the chosen hour, or the first one', () => {
    const starts = ['09:00', '14:00', '18:00']

    expect(nearestStart(starts, '17:30')).toBe('18:00')
    expect(nearestStart(starts, '11:30')).toBe('09:00')
    expect(nearestStart(starts, null)).toBe('09:00')
    expect(nearestStart([], '10:00')).toBeNull()
  })
})

describe('spreadStarts', () => {
  it('takes one start an hour', () => {
    expect(spreadStarts(['09:00', '09:05', '10:25', '10:30', '14:00'])).toEqual([
      '09:00',
      '10:25',
      '14:00',
    ])
  })

  it('keeps the first and the last of a long day', () => {
    const hours = Array.from(
      { length: 12 },
      (_, index) => `${String(index + 8).padStart(2, '0')}:00`,
    )

    const spread = spreadStarts(hours, 5)

    expect(spread).toHaveLength(5)
    expect([spread[0], spread[4]]).toEqual(['08:00', '19:00'])
  })
})
