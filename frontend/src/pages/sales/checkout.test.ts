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
  offCatalog,
  type PaymentState,
  paymentParts,
  productLine,
  saleRequest,
  sendAfterVisit,
  usableVouchers,
  voucherCap,
  type VoucherInfo,
  voucherLine,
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
      catalog_price: '140.00',
      catalog_price_max: null,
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
      catalog_price: '900.00',
      catalog_price_max: '1100.00',
      vat_rate: '8',
    },
  ],
  service_discount_pct: '10.00',
  product_discount_pct: '5.00',
  received_by: null,
  send_after_visit: false,
  after_visit_problem: '',
  packages: [],
}
const off: ClientDiscount = { on: false, servicePct: 10, productPct: 5 }
const on: ClientDiscount = { ...off, on: true }
const card: PaymentState = {
  method: 'card',
  split: false,
  second: 'cash',
  firstCents: null,
  receivedCents: null,
  voucher: null,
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

  it('adds up the totals and spots a price the price list does not give', () => {
    const [manicure, lips] = linesFromDraft(draft)
    const typed = { ...lips, listCents: 120000 }

    expect(checkoutTotals([manicure, typed], on)).toEqual({ total: 120600, discounts: 13400 })
    expect(offCatalog(typed)).toBe(true)
    expect(offCatalog({ ...lips, listCents: 100000 })).toBe(false)
    expect(offCatalog(manicure)).toBe(false)
    expect(offCatalog({ ...manicure, listCents: 20000 })).toBe(true)
    expect(offCatalog({ ...productLine(), listCents: 4500 })).toBe(false)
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
          list_price: '140.00',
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

describe('vouchers', () => {
  const amount: VoucherInfo = {
    code: 'K7P4M2XQ',
    kind: 'amount',
    value: '300.00',
    balance: '120.00',
    service: null,
    service_name: null,
    valid_until: '2027-06-30',
    status: 'active',
  }
  const pedicure: VoucherInfo = {
    ...amount,
    kind: 'service',
    service: 9,
    service_name: 'Pedicure',
    value: '150.00',
    balance: '150.00',
  }
  const [manicure] = linesFromDraft(draft)
  const voucherPays = { ...card, method: 'voucher' as const, second: 'card' as const }

  it('caps an amount voucher at its balance and pays the rest another way', () => {
    const cap = voucherCap(amount, [manicure], on)

    expect(cap).toBe(12000)
    expect(paymentParts({ ...voucherPays, voucher: amount }, 12600, cap)).toEqual([
      { method: 'voucher', cents: 12000 },
      { method: 'card', cents: 600 },
    ])
  })

  it('lets a service voucher pay its service, or the dearest cheaper one', () => {
    const own = { ...manicure, service: 9, listCents: 18000 }

    expect(voucherCap(pedicure, [manicure, own], off)).toBe(18000)
    expect(voucherCap(pedicure, [manicure], off)).toBe(14000)
    expect(voucherCap(pedicure, [{ ...manicure, listCents: 20000 }], off)).toBe(0)
    expect(voucherCap({ ...amount, status: 'expired' }, [manicure], off)).toBe(0)
  })

  it('offers the client her own vouchers that fit, the first to expire first', () => {
    const later = { ...amount, code: 'LATER', recipient: 1, valid_until: '2028-01-01' }
    const sooner = { ...amount, code: 'SOONER', recipient: 1, valid_until: '2027-01-01' }
    const gift = { ...amount, code: 'GIFT', recipient: 2 }
    const unknown = { ...amount, code: 'PAPER', recipient: null }
    const used = { ...amount, code: 'USED', recipient: 1, status: 'used' as const }
    const tooDear = { ...pedicure, code: 'DEAR', recipient: 1 }
    const all = [later, sooner, gift, unknown, used, tooDear]
    const dear = { ...manicure, listCents: 20000 }

    expect(usableVouchers(all, 1, [dear], off).map(({ code }) => code)).toEqual(['SOONER', 'LATER'])
    expect(usableVouchers(all, null, [dear], off)).toEqual([])
  })

  it('cannot pay for a voucher sold in the same sale', () => {
    const sold = { ...voucherLine(), listCents: 30000 }

    expect(voucherCap(amount, [sold], off)).toBe(0)
  })

  it('sends a voucher sold with its recipient and waits for her full name', () => {
    const sold = {
      ...voucherLine(),
      listCents: 10000,
      recipient: ' Ola Wrona ',
      recipientClient: 4,
    }

    expect(incompleteLines([{ ...sold, recipient: 'Ola' }])).toHaveLength(1)
    expect(incompleteLines([sold])).toEqual([])

    const body = saleRequest({
      lines: [manicure, sold],
      discount: off,
      payment: card,
      receivedBy: null,
      acceptWarnings: false,
    })

    expect(body.items[1]).toMatchObject({
      kind: 'voucher',
      list_price: '100.00',
      recipient_name: 'Ola Wrona',
      recipient: 4,
      discount: '0.00',
    })
    expect(body.payments).toEqual([
      { method: 'card', amount: '240.00', cash_received: null, voucher_code: undefined },
    ])
  })

  it('sends "Wyślij podziękowanie" only when it is unticked for a visit', () => {
    const base = {
      lines: [manicure],
      discount: off,
      payment: card,
      receivedBy: null,
      acceptWarnings: false,
    }
    const visit = { id: 7, version: 3 }

    expect(saleRequest({ ...base, booking: visit, sendAfterVisit: false })).toMatchObject({
      send_after_visit: false,
    })
    expect(saleRequest({ ...base, booking: visit, sendAfterVisit: true })).not.toHaveProperty(
      'send_after_visit',
    )
    expect(saleRequest({ ...base, sendAfterVisit: false })).not.toHaveProperty('send_after_visit')
  })

  it('sends the code of the voucher that pays', () => {
    const body = saleRequest({
      lines: [manicure],
      discount: off,
      payment: { ...voucherPays, voucher: amount },
      receivedBy: null,
      acceptWarnings: false,
    })

    expect(body.payments).toEqual([
      { method: 'voucher', amount: '120.00', cash_received: null, voucher_code: 'K7P4M2XQ' },
      { method: 'card', amount: '20.00', cash_received: null, voucher_code: undefined },
    ])
  })
})

describe('sendAfterVisit', () => {
  it('sends the tick only when the thank-you can go', () => {
    const offered = { send_after_visit: true, after_visit_problem: '' }

    expect(sendAfterVisit(offered, true)).toBe(true)
    expect(sendAfterVisit(offered, false)).toBe(false)
    expect(
      sendAfterVisit({ ...offered, after_visit_problem: 'Brak zgody na powiadomienia SMS.' }, true),
    ).toBeUndefined()
    expect(
      sendAfterVisit({ send_after_visit: false, after_visit_problem: '' }, true),
    ).toBeUndefined()
    expect(sendAfterVisit(undefined, true)).toBeUndefined()
  })
})
