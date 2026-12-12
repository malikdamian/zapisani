import type {
  Draft,
  SaleInputRequest,
  SaleItemInputRequest,
  SaleMethodEnum,
  SalePaymentInputRequest,
  Service,
} from '../../api/generated/model'
import { fromCents, toCents } from '../../lib/money'

/** The checkout form (mockup "Rozliczenie"). Amounts are whole grosze, as in `lib/money.ts`. */

export type CheckoutLine = {
  key: string
  kind: 'service' | 'product'
  bookingItem: number | null
  service: number | null
  name: string
  staffMember: number | null
  /** Null while the price of a range or a product is not typed. */
  listCents: number | null
  /** The price range of a service: its final price is typed. */
  range: { min: number; max: number } | null
  vatRate: '23' | '8'
  free: boolean
  /** A discount typed by hand; null follows the client's discount. */
  discountCents: number | null
  purchaseCents: number | null
}

export type ClientDiscount = { on: boolean; servicePct: number; productPct: number }

export type PaymentState = {
  method: SaleMethodEnum
  split: boolean
  second: SaleMethodEnum
  /** The first method's part when split; half of the total when not typed. */
  firstCents: number | null
  receivedCents: number | null
}

export type PaymentPart = { method: SaleMethodEnum; cents: number }

/** The methods offered now; vouchers come with the Vouchers module (VCH-1). */
export const CHECKOUT_METHODS: readonly SaleMethodEnum[] = ['cash', 'card', 'blik', 'transfer']

let nextKey = 0
const newKey = () => `line-${(nextKey += 1)}`

export function linesFromDraft(draft: Draft): CheckoutLine[] {
  return draft.items.map((item) => ({
    key: `item-${item.booking_item}`,
    kind: 'service',
    bookingItem: item.booking_item,
    service: item.service,
    name: item.name,
    staffMember: item.staff_member,
    listCents: item.price_max ? null : toCents(item.price),
    range: item.price_max ? { min: toCents(item.price), max: toCents(item.price_max) } : null,
    vatRate: item.vat_rate,
    free: false,
    discountCents: null,
    purchaseCents: null,
  }))
}

export function serviceLine(service: Service, staffMember: number | null): CheckoutLine {
  const range = service.price_max
    ? { min: toCents(service.price), max: toCents(service.price_max) }
    : null
  return {
    key: newKey(),
    kind: 'service',
    bookingItem: null,
    service: service.id,
    name: service.name,
    staffMember,
    listCents: range ? null : toCents(service.price),
    range,
    vatRate: service.vat_rate ?? '23',
    free: false,
    discountCents: null,
    purchaseCents: null,
  }
}

export function productLine(): CheckoutLine {
  return {
    key: newKey(),
    kind: 'product',
    bookingItem: null,
    service: null,
    name: '',
    staffMember: null,
    listCents: null,
    range: null,
    vatRate: '23',
    free: false,
    discountCents: null,
    purchaseCents: null,
  }
}

export function lineDiscount(line: CheckoutLine, discount: ClientDiscount): number {
  if (line.listCents === null) return 0
  if (line.free) return line.listCents
  if (line.discountCents !== null) return Math.min(line.discountCents, line.listCents)
  if (!discount.on) return 0
  const percent = line.kind === 'service' ? discount.servicePct : discount.productPct
  return Math.round((line.listCents * percent) / 100)
}

export function linePrice(line: CheckoutLine, discount: ClientDiscount): number {
  return (line.listCents ?? 0) - lineDiscount(line, discount)
}

export function checkoutTotals(lines: readonly CheckoutLine[], discount: ClientDiscount) {
  return lines.reduce(
    (sum, line) => ({
      total: sum.total + linePrice(line, discount),
      discounts: sum.discounts + lineDiscount(line, discount),
    }),
    { total: 0, discounts: 0 },
  )
}

export function outsideRange(line: CheckoutLine): boolean {
  const { range, listCents } = line
  return range !== null && listCents !== null && (listCents < range.min || listCents > range.max)
}

/** Lines that cannot be saved yet: a price to type, a product without a name or a service. */
export function incompleteLines(lines: readonly CheckoutLine[]): CheckoutLine[] {
  return lines.filter(
    (line) =>
      line.listCents === null ||
      (line.kind === 'product' && !line.name.trim()) ||
      (line.kind === 'service' && line.service === null),
  )
}

export function paymentParts(state: PaymentState, totalCents: number): PaymentPart[] {
  if (totalCents <= 0) return []
  if (!state.split) return [{ method: state.method, cents: totalCents }]
  const first = Math.min(state.firstCents ?? Math.round(totalCents / 2), totalCents)
  const parts = [{ method: state.method, cents: first }]
  return totalCents - first > 0
    ? [...parts, { method: state.second, cents: totalCents - first }]
    : parts
}

export function cashToPay(parts: readonly PaymentPart[]): number {
  return parts.filter((part) => part.method === 'cash').reduce((sum, part) => sum + part.cents, 0)
}

/** The change to give back; null until enough cash is typed. */
export function changeCents(state: PaymentState, parts: readonly PaymentPart[]): number | null {
  const cash = cashToPay(parts)
  if (!cash || state.receivedCents === null || state.receivedCents < cash) return null
  return state.receivedCents - cash
}

type SaleRequestInput = {
  lines: readonly CheckoutLine[]
  discount: ClientDiscount
  payment: PaymentState
  receivedBy: number | null
  booking?: { id: number; version: number }
  client?: number | null
  acceptWarnings: boolean
}

export function saleRequest(input: SaleRequestInput): SaleInputRequest {
  const { lines, discount, payment } = input
  const total = checkoutTotals(lines, discount).total
  const parts = paymentParts(payment, total)
  const items = lines.map((line): SaleItemInputRequest => ({
    kind: line.kind,
    booking_item: line.bookingItem,
    service: line.bookingItem ? null : line.service,
    name: line.kind === 'product' ? line.name.trim() : undefined,
    staff_member: line.staffMember,
    // A fixed price comes from the price list; the API wants only typed ones.
    list_price:
      (line.range || line.kind === 'product') && line.listCents !== null
        ? fromCents(line.listCents)
        : null,
    discount: line.free ? '0.00' : fromCents(lineDiscount(line, discount)),
    is_free: line.free,
    purchase_cost: line.purchaseCents === null ? null : fromCents(line.purchaseCents),
  }))
  const payments = parts.map((part): SalePaymentInputRequest => ({
    method: part.method,
    amount: fromCents(part.cents),
    cash_received:
      part.method === 'cash' && payment.receivedCents !== null
        ? fromCents(payment.receivedCents)
        : null,
  }))
  return {
    booking: input.booking?.id ?? null,
    version: input.booking?.version,
    client: input.booking ? null : (input.client ?? null),
    received_by: input.receivedBy,
    items,
    payments,
    accept_warnings: input.acceptWarnings,
  }
}

/** A typed amount ("120,5" or 120.5) in grosze; null for an empty field. */
export function centsOf(value: string | number): number | null {
  if (value === '' || Number.isNaN(Number(value))) return null
  return Math.round(Number(value) * 100)
}
