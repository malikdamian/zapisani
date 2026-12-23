import { describe, expect, it } from 'vitest'

import type { FittingPackage } from '../../api/generated/model'
import { noShowOffers, packageOutlook } from './outlook'

const karnet = (services: number[], left: number, booked: number) =>
  ({ services, left, treatments: 6, booked }) as unknown as FittingPackage

it('counts the visit in the form on top of the booked ones', () => {
  const packages = [karnet([2, 3], 4, 3)]

  expect(packageOutlook(packages, 2, [2, 3, 8])).toEqual({ left: 4, treatments: 6, needed: 5 })
  expect(packageOutlook(packages, 2)).toEqual({ left: 4, treatments: 6, needed: 3 })
  expect(packageOutlook(packages, 8, [8])).toBeNull()
})

it('does not count a visit being changed twice', () => {
  expect(packageOutlook([karnet([2], 4, 3)], 2, [2], [2])?.needed).toBe(3)
})

it('adds up karnety for the same service', () => {
  const packages = [karnet([2], 1, 3), karnet([2, 5], 6, 4)]

  expect(packageOutlook(packages, 2)).toEqual({ left: 7, treatments: 12, needed: 4 })
})

describe('noShowOffers', () => {
  const items = [
    { id: 11, service: 2, service_name: 'Manicure' },
    { id: 12, service: 2, service_name: 'Manicure' },
    { id: 13, service: 8, service_name: 'Henna' },
  ]
  const short = { ...karnet([2], 1, 3), id: 4, name: 'Seria' }

  it('offers the karnet for each service it includes', () => {
    expect(noShowOffers(items, [short], [])).toEqual([
      { item: 11, service: 'Manicure', name: 'Seria', treatments: 6, left: 0 },
      { item: 12, service: 'Manicure', name: 'Seria', treatments: 6, left: 0 },
    ])
  })

  it('goes on to the next karnet when the last treatment is chosen', () => {
    const next = { ...karnet([2], 5, 3), id: 5, name: 'Nowy' }

    expect(noShowOffers(items, [short], [11]).map((offer) => offer.item)).toEqual([11])
    expect(noShowOffers(items, [short], [12]).map((offer) => offer.item)).toEqual([11, 12])
    expect(noShowOffers(items, [short, next], [11]).map(({ name, left }) => [name, left])).toEqual([
      ['Seria', 0],
      ['Nowy', 4],
    ])
  })

  it('offers nothing without a karnet', () => {
    expect(noShowOffers(items, [], [])).toEqual([])
  })
})
