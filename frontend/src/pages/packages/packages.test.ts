import { describe, expect, it } from 'vitest'

import type { Package, PackagePayment, PackageUse } from '../../api/generated/model'
import {
  byState,
  earlierProblems,
  packageHistory,
  sellsPackages,
  termsProblem,
  treatmentCents,
} from './packages'

const use = (id: number, date: string): PackageUse => ({
  id,
  kind: 'treatment',
  count: 1,
  number: id,
  value: '200.00',
  date,
  booking_item: null,
  service_name: null,
  staff_member: null,
  staff_member_name: null,
  created_by_name: null,
  note: '',
})

const payment = (sale: number, date: string): PackagePayment => ({
  sale,
  date,
  amount: '600.00',
  methods: ['card'],
  received_by_name: null,
  is_sale: sale === 1,
})

describe('packageHistory', () => {
  it('puts uses and payments together, newest first', () => {
    const history = packageHistory({
      uses: [use(1, '2026-09-14'), use(2, '2026-12-09')],
      payments: [payment(1, '2026-09-14'), payment(2, '2026-12-09')],
      refund: { date: '2026-12-09', amount: '300.00', method: 'cash' },
    })

    expect(
      history.map((event) =>
        event.kind === 'use'
          ? `use ${event.use.id}`
          : event.kind === 'payment'
            ? `payment ${event.payment.sale}`
            : 'refund',
      ),
    ).toEqual(['refund', 'use 2', 'payment 2', 'use 1', 'payment 1'])
  })
})

describe('termsProblem', () => {
  const terms = { treatments: 6, priceCents: 120000, firstCents: null, instalments: false }

  it('accepts the whole price or a first instalment up to it', () => {
    expect(termsProblem(terms)).toBeNull()
    expect(termsProblem({ ...terms, instalments: true, firstCents: 60000 })).toBeNull()
    expect(termsProblem({ ...terms, instalments: true, firstCents: 120000 })).toBeNull()
  })

  it('says what is missing or wrong', () => {
    expect(termsProblem({ ...terms, treatments: null })).toBe('treatments')
    expect(termsProblem({ ...terms, treatments: 101 })).toBe('treatments')
    expect(termsProblem({ ...terms, priceCents: 0 })).toBe('price')
    expect(termsProblem({ ...terms, priceCents: 5 })).toBe('price')
    expect(termsProblem({ ...terms, instalments: true })).toBe('first')
    expect(termsProblem({ ...terms, instalments: true, firstCents: 120001 })).toBe('firstTooHigh')
  })
})

it('counts the price of one treatment to the grosz', () => {
  expect(treatmentCents(100000, 7)).toBe(14286)
  expect(treatmentCents(100000, null)).toBeNull()
  expect(treatmentCents(null, 6)).toBeNull()
})

it('lets people sell karnety only with the cash desk and checkout', () => {
  expect(sellsPackages({ permissions: ['cash_desk', 'close_visits'] })).toBe(true)
  expect(sellsPackages({ permissions: ['close_visits'] })).toBe(false)
})

it('keeps a used karnet open while money is owed', () => {
  const karnety = [
    { id: 1, status: 'active', owed: '0.00' },
    { id: 2, status: 'used', owed: '100.00' },
    { id: 3, status: 'expired', owed: '0.00' },
    { id: 4, status: 'ended', owed: '50.00' },
  ] as Package[]
  const { open, finished } = byState(karnety)

  expect([open.map(({ id }) => id), finished.map(({ id }) => id)]).toEqual([
    [1, 2],
    [3, 4],
  ])
})

describe('a karnet sold before the switch-over', () => {
  const karnet = {
    client: { id: 1 },
    kind: '7',
    name: '',
    services: [],
    treatments: 6,
    used: 2,
    priceCents: 60000,
    owedCents: 15000,
    validUntil: '2027-12-31',
  }

  it('is right when every field is', () => {
    expect(earlierProblems(karnet)).toEqual([])
    expect(earlierProblems({ ...karnet, used: 5, owedCents: 60000 })).toEqual([])
  })

  it('names every empty field, also the last day', () => {
    expect(earlierProblems({ ...karnet, validUntil: null })).toEqual(['validUntil'])
    expect(
      earlierProblems({
        ...karnet,
        client: null,
        kind: null,
        treatments: null,
        used: null,
        priceCents: null,
        owedCents: null,
      }),
    ).toEqual(['client', 'kind', 'treatments', 'used', 'price', 'owed'])
  })

  it('needs a name and services when it is not from the list', () => {
    expect(earlierProblems({ ...karnet, kind: 'other', name: ' ' })).toEqual(['name', 'services'])
    expect(earlierProblems({ ...karnet, kind: 'other', name: 'Laser', services: ['3'] })).toEqual(
      [],
    )
  })

  it('leaves a treatment and owes no more than its price', () => {
    expect(earlierProblems({ ...karnet, used: 6 })).toEqual(['used'])
    expect(earlierProblems({ ...karnet, owedCents: 60001 })).toEqual(['owed'])
    expect(earlierProblems({ ...karnet, treatments: 101 })).toEqual(['treatments'])
  })
})
