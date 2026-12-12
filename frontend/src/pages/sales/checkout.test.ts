import { describe, expect, it } from 'vitest'

import type { Draft } from '../../api/generated/model'
import {
  centsOf,
  changeCents,
  checkoutTotals,
  type ClientDiscount,
  incompleteLines,
  lineDiscount,
  linesFromDraft,
  outsideRange,
  type PaymentState,
  paymentParts,
  productLine,
  saleRequest,
} from './checkout'

const draft: Draft = {
  booking: 7,
  version: 3,
  client: { id: 1, first_name: 'Zofia', last_name: 'Lis', phone: '', alert: '' },
  items: [
    {
      booking_item: 11,
      service: 2,
      name: 'Manicure hybrydowy',
      staff_member: 5,
      staff_member_name: 'Basia N.',
      price: '140.00',
      price_max: null,
      vat_rate: '23',
    },
    {
      booking_item: 12,
      service: 3,
      name: 'Powiększanie ust',
      staff_member: 6,
      staff_member_name: 'Anna M.',
      price: '900.00',
      price_max: '1100.00',
      vat_rate: '8',
    },
  ],
  service_discount_pct: '10.00',
  product_discount_pct: '5.00',
  received_by: null,
}
const off: ClientDiscount = { on: false, servicePct: 10, productPct: 5 }
const on: ClientDiscount = { ...off, on: true }
const card: PaymentState = {
  method: 'card',
  split: false,
  second: 'cash',
  firstCents: null,
  receivedCents: null,
}

describe('lines', () => {
  it('takes the visit services; a range waits for its price', () => {
    const [manicure, lips] = linesFromDraft(draft)

    expect(manicure.listCents).toBe(14000)
    expect(lips.listCents).toBeNull()
    expect(lips.range).toEqual({ min: 90000, max: 110000 })
    expect(incompleteLines([manicure, lips])).toEqual([lips])
  })

  it("applies the client's discount, a typed discount or a free item", () => {
    const [manicure] = linesFromDraft(draft)
    const product = { ...productLine(), name: 'Oliwka', listCents: 4500 }

    expect(lineDiscount(manicure, off)).toBe(0)
    expect(lineDiscount(manicure, on)).toBe(1400)
    expect(lineDiscount(product, on)).toBe(225)
    expect(lineDiscount({ ...manicure, discountCents: 2000 }, on)).toBe(2000)
    expect(lineDiscount({ ...manicure, discountCents: 99999 }, on)).toBe(14000)
    expect(lineDiscount({ ...manicure, free: true }, on)).toBe(14000)
  })

  it('adds up the totals and spots a price outside the range', () => {
    const [manicure, lips] = linesFromDraft(draft)
    const typed = { ...lips, listCents: 120000 }

    expect(checkoutTotals([manicure, typed], on)).toEqual({ total: 120600, discounts: 13400 })
    expect(outsideRange(typed)).toBe(true)
    expect(outsideRange({ ...lips, listCents: 100000 })).toBe(false)
  })
})

describe('payments', () => {
  it('pays the total with one method, or splits it', () => {
    expect(paymentParts(card, 12600)).toEqual([{ method: 'card', cents: 12600 }])
    expect(paymentParts({ ...card, split: true }, 12601)).toEqual([
      { method: 'card', cents: 6301 },
      { method: 'cash', cents: 6300 },
    ])
    expect(paymentParts({ ...card, split: true, firstCents: 2000 }, 12600)).toEqual([
      { method: 'card', cents: 2000 },
      { method: 'cash', cents: 10600 },
    ])
    expect(paymentParts(card, 0)).toEqual([])
  })

  it('gives change only for enough cash', () => {
    const cash = { ...card, method: 'cash' as const }
    const parts = paymentParts(cash, 12600)

    expect(changeCents({ ...cash, receivedCents: 20000 }, parts)).toBe(7400)
    expect(changeCents({ ...cash, receivedCents: 10000 }, parts)).toBeNull()
    expect(changeCents(card, paymentParts(card, 12600))).toBeNull()
  })
})

describe('saleRequest', () => {
  it('sends typed prices, discounts and the cash received', () => {
    const [manicure, lips] = linesFromDraft(draft)
    const lines = [manicure, { ...lips, listCents: 100000 }]

    const body = saleRequest({
      lines,
      discount: on,
      payment: { ...card, method: 'cash', receivedCents: 2_000_000 },
      receivedBy: 5,
      booking: { id: 7, version: 3 },
      acceptWarnings: false,
    })

    expect(body).toEqual({
      booking: 7,
      version: 3,
      client: null,
      received_by: 5,
      items: [
        {
          kind: 'service',
          booking_item: 11,
          service: null,
          name: undefined,
          staff_member: 5,
          list_price: null,
          discount: '14.00',
          is_free: false,
          purchase_cost: null,
        },
        {
          kind: 'service',
          booking_item: 12,
          service: null,
          name: undefined,
          staff_member: 6,
          list_price: '1000.00',
          discount: '100.00',
          is_free: false,
          purchase_cost: null,
        },
      ],
      payments: [{ method: 'cash', amount: '1026.00', cash_received: '20000.00' }],
      accept_warnings: false,
    })
  })
})

describe('centsOf', () => {
  it('reads typed amounts', () => {
    expect(centsOf('120.5')).toBe(12050)
    expect(centsOf(19.99)).toBe(1999)
    expect(centsOf('')).toBeNull()
  })
})
