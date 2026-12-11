import { describe, expect, it } from 'vitest'

import type { Station } from '../../api/generated/model'
import { stationsToArchive } from './stations'

const stations: Station[] = [1, 2, 3].map((id) => ({
  id,
  resource_type: 7,
  name: `Manicure ${id}`,
  is_archived: false,
}))
const names = (list: Station[]) => list.map((station) => station.name)

describe('stationsToArchive', () => {
  it('takes the last stations when the count goes down', () => {
    expect(names(stationsToArchive(stations, 1))).toEqual(['Manicure 2', 'Manicure 3'])
  })

  it('takes none when the count stays or goes up', () => {
    expect(stationsToArchive(stations, 3)).toEqual([])
    expect(stationsToArchive(stations, 5)).toEqual([])
  })

  it('takes none while the count is not valid yet', () => {
    expect(stationsToArchive(stations, 0)).toEqual([])
    expect(stationsToArchive(stations, Number.NaN)).toEqual([])
  })
})
