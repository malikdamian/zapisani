import { describe, expect, it } from 'vitest'

import { placeEvents, STRIP } from './dayLayout'

const visit = (start: number, end: number, cancelled = false) => ({ start, end, cancelled })

describe('placeEvents', () => {
  it('gives the whole width to visits that only touch', () => {
    expect(placeEvents([visit(9, 10), visit(10, 11)])).toEqual([
      { left: 0, width: 100 },
      { left: 0, width: 100 },
    ])
  })

  it('shares the width between visits at the same time', () => {
    expect(placeEvents([visit(9, 11), visit(10, 12)])).toEqual([
      { left: 0, width: 50 },
      { left: 50, width: 50 },
    ])
  })

  it('stretches a visit over a column that is free at its time', () => {
    const [long, short, later] = placeEvents([visit(9, 12), visit(9, 10), visit(11, 13)])

    expect(long).toEqual({ left: 0, width: 50 })
    expect(short).toEqual({ left: 50, width: 50 })
    expect(later).toEqual({ left: 50, width: 50 })
  })

  it('leaves a cancelled visit only a strip where a new one is booked', () => {
    expect(placeEvents([visit(11, 12, true), visit(11, 12)])).toEqual([
      { left: 100 - STRIP, width: STRIP },
      { left: 0, width: 100 - STRIP },
    ])
  })

  it('keeps a cancelled visit wide while its time is free', () => {
    expect(placeEvents([visit(9, 10), visit(11, 12, true)])).toEqual([
      { left: 0, width: 100 },
      { left: 0, width: 100 },
    ])
  })

  it('has nothing to place in an empty column', () => {
    expect(placeEvents([])).toEqual([])
  })
})
