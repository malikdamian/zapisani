import { describe, expect, it } from 'vitest'

import { readChoice, toggleService, totals, writeChoice } from './choice'
import { makeSalon } from './testSalon'

const salon = makeSalon()
const read = (query: string) => readChoice(new URLSearchParams(query), salon)

describe('the choice in the address', () => {
  it('survives a reload', () => {
    const query = 'services=2,1&person=7&week=2027-01-04&day=2027-01-05&time=10:15'
    const choice = read(query)
    expect(choice).toEqual({
      services: [2, 1],
      person: 7,
      week: '2027-01-04',
      day: '2027-01-05',
      time: '10:15',
    })
    expect(readChoice(writeChoice(choice), salon)).toEqual(choice)
  })

  it('leaves out what the salon does not offer and what is not a date', () => {
    expect(read('services=1,99,1,x&person=99&day=tomorrow&time=<b>')).toEqual({
      services: [1],
      person: null,
      week: null,
      day: null,
      time: null,
    })
  })

  it('leaves out a person who does not do all the services', () => {
    expect(read('services=1&person=8').person).toBe(8)
    expect(read('services=1,2&person=8').person).toBeNull()
  })

  it('starts the time again after another service', () => {
    const choice = read('services=1&person=7&day=2027-01-05&time=10:15')
    expect(toggleService(choice, 2)).toEqual({
      services: [1, 2],
      person: null,
      week: null,
      day: null,
      time: null,
    })
    expect(toggleService(choice, 1).services).toEqual([])
  })
})

describe('totals', () => {
  it('adds the length and the price, "from" with a range', () => {
    const [manicure, pedicure, , laser] = salon.categories.flatMap(({ services }) => services)
    expect(totals([manicure, pedicure])).toEqual({ minutes: 165, price: 290, isFrom: false })
    expect(totals([manicure, laser])).toEqual({ minutes: 150, price: 580, isFrom: true })
  })
})
