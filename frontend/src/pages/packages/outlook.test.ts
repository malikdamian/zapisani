import { expect, it } from 'vitest'

import type { FittingPackage } from '../../api/generated/model'
import { packageOutlook } from './outlook'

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
