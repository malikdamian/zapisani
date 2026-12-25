import { describe, expect, it } from 'vitest'

import type { ServiceCategory } from '../../../api/generated/model'
import { addOnsOf, fits, shorten } from './addOns'

const category = (id: number, name: string, services: [number, string, boolean?][]) =>
  ({
    id,
    name,
    position: 0,
    services: services.map(([serviceId, serviceName, archived = false]) => ({
      id: serviceId,
      name: serviceName,
      is_archived: archived,
    })),
  }) as unknown as ServiceCategory

const face = category(1, 'Twarz', [
  [1, 'RF twarz'],
  [2, 'Peeling'],
  [3, 'Stary zabieg', true],
])
const laser = category(2, 'Laser', [[4, 'Laser łydki']])

describe('fits', () => {
  it('names a category when the add-on fits all its active services', () => {
    expect(fits({ services: [2, 1] }, [face, laser])).toEqual({
      categories: ['Twarz'],
      services: [],
    })
  })

  it('names single services, also the only one of a category and archived ones', () => {
    expect(fits({ services: [4, 1] }, [face, laser]).services).toEqual(['RF twarz', 'Laser łydki'])
    expect(fits({ services: [1, 2, 3] }, [face, laser])).toEqual({
      categories: ['Twarz'],
      services: ['Stary zabieg'],
    })
  })
})

it('shortens a long list, but never hides only one name', () => {
  expect(shorten(['a', 'b', 'c'], 2)).toEqual({ shown: ['a', 'b', 'c'], more: 0 })
  expect(shorten(['a', 'b', 'c', 'd'], 2)).toEqual({ shown: ['a', 'b'], more: 2 })
})

it('finds the active add-ons of a service', () => {
  const lamp = { id: 1, services: [1, 2], is_archived: false }
  const old = { id: 2, services: [1], is_archived: true }

  expect(addOnsOf(1, [lamp, old])).toEqual([lamp])
  expect(addOnsOf(4, [lamp, old])).toEqual([])
})
