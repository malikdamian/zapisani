import { describe, expect, it } from 'vitest'

import type { AddOn, Draft, PackageOffer } from '../../api/generated/model'
import {
  addOnChoices,
  centsOf,
  changeCents,
  checkoutTotals,
  type ClientDiscount,
  coveredCents,
  incompleteLines,
  insertAddOn,
  instalmentLine,
  karnetOfOffer,
  leftAfter,
  lineDiscount,
  linesFromDraft,
  newKarnetLine,
  offCatalog,
  type OwnPackage,
  owedPackages,
  payableLines,
  type PaymentState,
  paymentParts,
  planPackages,
  productLine,
  saleRequest,
  sendAfterVisit,
  sendsCare,
  thanksTime,
  usableVouchers,
  voucherCap,
  type VoucherInfo,
  voucherLine,
  switchDiscountUnit,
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
      add_ons: [],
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
      add_ons: [],
    },
  ],
  service_discount_pct: '10.00',
  product_discount_pct: '5.00',
  received_by: null,
  send_after_visit: false,
  after_visit_problem: '',
  after_visit_at: null,
  after_visit_at_with_care: null,
  send_care: false,
  care_problem: '',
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

  it('takes a typed percent of the list price', () => {
    const [manicure] = linesFromDraft(draft)
    const tenth = { ...manicure, discountPct: 10 }

    expect(lineDiscount(tenth, off)).toBe(1400)
    expect(lineDiscount({ ...tenth, listCents: 20000 }, off)).toBe(2000)
    expect(lineDiscount({ ...tenth, discountPct: 250 }, off)).toBe(14000)
    expect(lineDiscount({ ...tenth, discountPct: 0 }, on)).toBe(0)
  })

  it('changes the unit of a discount and keeps the number', () => {
    const [manicure] = linesFromDraft(draft)
    const typed = { ...manicure, discountCents: 1000 }

    expect(switchDiscountUnit(typed, off)).toEqual({ discountCents: null, discountPct: 10 })
    expect(switchDiscountUnit({ ...manicure, discountPct: 15 }, on)).toEqual({
      discountCents: 1500,
      discountPct: null,
    })
  })

  it("shows the client's own discount in percent and follows it again in złoty", () => {
    const [manicure] = linesFromDraft(draft)
    const percent = { ...manicure, ...switchDiscountUnit(manicure, on) }

    expect(percent.discountPct).toBe(10)
    expect(switchDiscountUnit(percent, on)).toEqual({ discountCents: null, discountPct: null })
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

describe('add-ons', () => {
  const lamp = {
    booking_add_on: 21,
    add_on: 1,
    name: 'Lampa LED',
    price: '50.00',
    catalog_price: '60.00',
    vat_rate: '23',
  } as const
  const [first, second] = draft.items
  const visit: Draft = { ...draft, items: [{ ...first, add_ons: [lamp] }, second] }
  const onList = (id: number, name: string, fields: Partial<AddOn> = {}): AddOn => ({
    id,
    name,
    price: '40.00',
    services: [2],
    position: id,
    is_archived: false,
    ...fields,
  })
  const list = [
    onList(1, 'Lampa LED'),
    onList(2, 'Maska'),
    onList(3, 'Stary', { is_archived: true }),
    onList(4, 'Do ust', { services: [3] }),
  ]
  const lines = linesFromDraft(visit)
  const names = (choices: { name: string }[]) => choices.map((line) => line.name)

  it('stand under their service with the discount on services', () => {
    expect(lines.map((line) => [line.kind, line.name])).toEqual([
      ['service', 'Manicure hybrydowy'],
      ['addon', 'Lampa LED'],
      ['service', 'Powiększanie ust'],
    ])
    expect(lineDiscount(lines[1], on)).toBe(500)
    expect(offCatalog(lines[1])).toBe(true)
  })

  it('offer what fits, and what was taken off as it was', () => {
    expect(names(addOnChoices(visit.items[0], lines, list))).toEqual(['Maska'])
    expect(names(addOnChoices(second, lines, list))).toEqual(['Do ust'])

    const without = lines.filter((line) => line.kind !== 'addon')
    const [back, mask] = addOnChoices(visit.items[0], without, list)
    expect([back.bookingAddOn, back.listCents]).toEqual([21, 5000])
    expect(names(insertAddOn(insertAddOn(without, back), mask))).toEqual([
      'Manicure hybrydowy',
      'Lampa LED',
      'Maska',
      'Powiększanie ust',
    ])
  })

  it('are never paid with a karnet or a service voucher', () => {
    const karnet: OwnPackage = {
      id: 5,
      name: 'Manicure',
      services: [2],
      treatments: 6,
      left: 4,
      value_left: '400.00',
      valid_until: '2027-12-01',
      status: 'active',
      owed: '0.00',
    }
    const own = lines.slice(0, 2)
    const covers = planPackages(own, [karnet])
    const request = saleRequest({
      lines: own,
      covers,
      discount: off,
      payment: card,
      receivedBy: null,
      booking: { id: 7, version: 3 },
      visitAddOns: [21],
      acceptWarnings: false,
    })

    expect(request.payments).toMatchObject([
      { method: 'package', item: 0, package: 5 },
      { method: 'card', amount: '50.00' },
    ])
    expect(request.items[1]).toMatchObject({ kind: 'addon', booking_add_on: 21 })
    expect(request.items[1]).not.toHaveProperty('booking_item')
    expect(request).not.toHaveProperty('removed_add_ons')
  })

  it('tell the API what was added and what was not done', () => {
    const [mask] = addOnChoices(visit.items[0], lines, list)
    const request = saleRequest({
      lines: [lines[0], mask],
      discount: off,
      payment: card,
      receivedBy: null,
      booking: { id: 7, version: 3 },
      visitAddOns: [21],
      acceptWarnings: false,
    })

    expect(request.items[1]).toMatchObject({ booking_item: 11, add_on: 2, list_price: '40.00' })
    expect(request.removed_add_ons).toEqual([21])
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

describe('advice after the visit', () => {
  const offered: Draft = {
    ...draft,
    send_after_visit: true,
    after_visit_at: '2026-12-22T15:10:00Z',
    after_visit_at_with_care: '2026-12-23T13:10:00Z',
    send_care: true,
  }

  it('sends the tick only when the advice can go', () => {
    expect(sendsCare(offered, false)).toBe(false)
    expect(sendsCare({ ...offered, care_problem: 'Brak zgody.' }, false)).toBeUndefined()
    expect(sendsCare(draft, false)).toBeUndefined()
  })

  it('moves the thank-you to the next day while the advice goes', () => {
    expect(thanksTime(offered, true)).toEqual({ at: '2026-12-23T13:10:00Z', moved: true })
    expect(thanksTime(offered, false)).toEqual({ at: '2026-12-22T15:10:00Z', moved: false })
    expect(thanksTime({ ...offered, care_problem: 'Brak zgody.' }, true)?.moved).toBe(false)
    expect(thanksTime(draft, true)).toBeUndefined()
  })
})

describe('karnety', () => {
  const karnet: OwnPackage = {
    id: 4,
    name: 'Manicure',
    services: [2],
    treatments: 6,
    left: 4,
    value_left: '400.00',
    valid_until: '2028-03-14',
    status: 'active',
    owed: '300.00',
  }
  const offer = {
    id: 9,
    name: 'Usta',
    services: [3],
    treatments: 3,
    price: '1000.00',
  } as unknown as PackageOffer
  const [manicure, lips] = linesFromDraft(draft)
  const again = { ...manicure, key: 'again', bookingItem: null }
  const sold = { ...newKarnetLine(), ...karnetOfOffer(offer) }

  it('ticks a karnet that fits and leaves the other services to pay', () => {
    const covers = planPackages([manicure, lips], [karnet])

    expect(covers.get(manicure.key)).toMatchObject({
      ticked: true,
      package: 4,
      number: 3,
      left: 3,
      cents: 10000,
    })
    expect(covers.has(lips.key)).toBe(false)
    expect(payableLines([manicure, lips], covers)).toEqual([lips])
    expect(coveredCents(covers)).toBe(10000)
  })

  it('brings the price back when unticked, and keeps the offer', () => {
    const lines = [{ ...manicure, usePackage: false }]
    const covers = planPackages(lines, [karnet])

    expect(covers.get(manicure.key)).toMatchObject({ ticked: false, left: 3 })
    expect(payableLines(lines, covers)).toEqual(lines)
    expect(coveredCents(covers)).toBe(0)
    expect(leftAfter(covers)).toEqual([])
  })

  it('takes treatments one by one; the last one takes the rounding', () => {
    const covers = planPackages([manicure, again], [{ ...karnet, left: 2, value_left: '66.67' }])

    expect([...covers.values()].map(({ number, cents }) => [number, cents])).toEqual([
      [5, 3334],
      [6, 3333],
    ])
    expect(leftAfter(covers).map(({ left }) => left)).toEqual([0])
    const short = planPackages([manicure, again], [{ ...karnet, left: 1 }])
    expect(short.has(again.key)).toBe(false)
  })

  it('does not use one past its date or for a free service', () => {
    expect(planPackages([manicure], [{ ...karnet, status: 'expired' }]).size).toBe(0)
    expect(planPackages([{ ...manicure, free: true }], [karnet]).size).toBe(0)
  })

  it('uses a karnet sold in the same checkout', () => {
    const covers = planPackages([lips, sold], [])
    const request = saleRequest({
      lines: [lips, { ...sold, listCents: 50000 }],
      covers,
      discount: on,
      payment: card,
      receivedBy: null,
      booking: { id: 7, version: 3 },
      acceptWarnings: false,
    })

    expect(covers.get(lips.key)).toMatchObject({ package: null, lineKey: sold.key, cents: 33333 })
    expect(request.items[1]).toMatchObject({
      kind: 'package',
      package_offer: 9,
      treatments: 3,
      package_price: '1000.00',
      list_price: '500.00',
      discount: '0.00',
    })
    expect(request.payments).toEqual([
      { method: 'package', item: 0, package_item: 1 },
      expect.objectContaining({ method: 'card', amount: '500.00' }),
    ])
  })

  it('closes a visit with a karnet alone, without another method', () => {
    const request = saleRequest({
      lines: [manicure],
      covers: planPackages([manicure], [karnet]),
      discount: on,
      payment: card,
      receivedBy: null,
      booking: { id: 7, version: 3 },
      acceptWarnings: false,
    })

    expect(request.items[0]).toMatchObject({ list_price: null, discount: '0.00' })
    expect(request.payments).toEqual([{ method: 'package', item: 0, package: 4 }])
  })

  it('offers an instalment until it is in the checkout', () => {
    const instalment = instalmentLine(karnet)

    expect(owedPackages([karnet], [])).toEqual([karnet])
    expect(owedPackages([karnet], [instalment])).toEqual([])
    expect(owedPackages([{ ...karnet, owed: '0.00' }], [])).toEqual([])
    expect(instalment.listCents).toBe(30000)
    expect(incompleteLines([instalment])).toEqual([])
    expect(incompleteLines([{ ...instalment, listCents: 30001 }])).toHaveLength(1)
  })

  it('waits for the kind and for an amount up to the price', () => {
    expect(incompleteLines([newKarnetLine()])).toHaveLength(1)
    expect(incompleteLines([sold])).toEqual([])
    expect(incompleteLines([{ ...sold, listCents: 100001 }])).toHaveLength(1)
    expect(incompleteLines([{ ...sold, listCents: 0 }])).toHaveLength(1)
  })
})
