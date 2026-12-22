import { describe, expect, it } from 'vitest'

import type { StationType } from '../../../api/generated/model'
import { chooseStations, ownStations } from './stations'

const type = (id: number, units: [number, boolean][], is_archived = false) =>
  ({
    id,
    name: `Typ ${id}`,
    is_archived,
    units: units.map(([unit, archived]) => ({ id: unit, is_archived: archived })),
  }) as unknown as StationType

const types = [
  type(1, [
    [11, false],
    [12, false],
    [13, true],
  ]),
  type(2, [[21, false]]),
  type(3, [[31, false]], true),
]

describe('own stations', () => {
  it('may be several of one type, without archived ones', () => {
    expect([...ownStations([11, 12, 13, 31], types)]).toEqual([11, 12])
  })

  it('change for one type at a time', () => {
    const units = types[0].units

    expect([...chooseStations(new Set([11, 21]), units, [11, 12])].sort()).toEqual([11, 12, 21])
    expect([...chooseStations(new Set([11, 21]), units, [])]).toEqual([21])
  })
})
