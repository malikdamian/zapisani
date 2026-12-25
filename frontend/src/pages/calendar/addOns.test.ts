import { describe, expect, it } from 'vitest'

import type { AddOn } from '../../api/generated/model'
import {
  addOnsAgain,
  keepsLength,
  offeredAddOns,
  type RowAddOn,
  toggleAddOn,
  withAddOnNames,
  withoutTime,
  withTime,
} from './addOns'

const addOn = (id: number, name: string, minutes: number, fields: Partial<AddOn> = {}): AddOn => ({
  id,
  name,
  price: '50.00',
  extra_minutes: minutes,
  vat_rate: '23',
  services: [1],
  position: id,
  is_archived: false,
  ...fields,
})
const LAMP = addOn(1, 'Lampa LED', 10)
const NECK = addOn(2, 'Szyja', 15)
const LIST = [LAMP, NECK, addOn(3, 'Inna usługa', 5, { services: [2] })]

const ticked = (id: number, minutes: number): RowAddOn => ({
  addOn: id,
  name: LIST[id - 1].name,
  price: '50.00',
  minutes,
})
const row = (minutes: number | null, ...addOns: RowAddOn[]) => ({ service: 1, minutes, addOns })

describe('offeredAddOns', () => {
  it('offers what fits the service', () => {
    expect(offeredAddOns(row(60), LIST).map(({ name, ticked: on }) => [name, on])).toEqual([
      ['Lampa LED', false],
      ['Szyja', false],
    ])
    expect(offeredAddOns({ service: null, minutes: null }, LIST)).toEqual([])
  })

  it('keeps the price of the visit and an add-on that left the list', () => {
    const mine = { ...ticked(1, 0), price: '45.00' }
    const list = [LAMP, { ...NECK, is_archived: true }]
    expect(offeredAddOns(row(75, mine, ticked(2, 15)), list)).toEqual([
      { ...mine, minutes: 10, ticked: true },
      { ...ticked(2, 15), ticked: true },
    ])
  })
})

describe('the length', () => {
  const toggle = (from: ReturnType<typeof row>, index: number) =>
    toggleAddOn(from, offeredAddOns(from, LIST)[index], LIST)

  it('follows the ticked add-ons', () => {
    const one = toggle(row(60), 0)
    expect(one).toEqual({ minutes: 70, addOns: [ticked(1, 10)] })
    expect(toggle(row(70, ticked(1, 10)), 1).minutes).toBe(85)
    expect(toggle(row(70, ticked(1, 10)), 0)).toEqual({ minutes: 60, addOns: [] })
  })

  it('keeps what was typed by hand and never falls to nothing', () => {
    expect(toggle(row(75), 0).minutes).toBe(85)
    expect(toggle(row(null), 0).minutes).toBeNull()
    expect(toggle(row(10, ticked(1, 10)), 0).minutes).toBe(5)
  })

  it('stays when add-ons are added without their time', () => {
    const short = { service: 1, ...withoutTime(row(85, ticked(1, 10), ticked(2, 15))) }
    expect(short.minutes).toBe(60)
    expect(keepsLength(short, LIST)).toBe(true)
    expect(withTime(short, LIST).minutes).toBe(85)

    const kept = row(60, ticked(1, 0))
    expect(toggle(kept, 1)).toEqual({ minutes: 60, addOns: [ticked(1, 0), ticked(2, 0)] })
    expect(keepsLength(row(60), LIST)).toBe(false)
  })
})

it('books again with the add-ons still on the list, at its prices', () => {
  const old = row(85, { ...ticked(1, 10), price: '45.00' }, ticked(2, 15))
  const list = [
    { ...LAMP, extra_minutes: 20 },
    { ...NECK, is_archived: true },
  ]

  expect(addOnsAgain(old, list)).toEqual({ minutes: 80, addOns: [ticked(1, 20)] })
  expect(addOnsAgain(row(60, ticked(1, 0)), list).minutes).toBe(60)
})

it('names the service with its add-ons', () => {
  const extra = { id: 1, add_on: 1, name: 'Lampa LED', price: null, extra_minutes: 10 }
  expect(withAddOnNames({ service_name: 'RF', add_ons: [extra] })).toBe('RF + Lampa LED')
})
