import type {
  Draft,
  SaleInputRequest,
  SaleItemInputRequest,
  SaleMethodEnum,
  SalePaymentInputRequest,
  Service,
  Voucher,
} from '../../api/generated/model'
import { fromCents, toCents } from '../../lib/money'
import { hasFullName } from '../vouchers/vouchers'

/** The checkout form (mockup "Rozliczenie"). Amounts are whole grosze, as in `lib/money.ts`. */

export type CheckoutLine = {
  key: string
  kind: 'service' | 'product' | 'voucher'
  bookingItem: number | null
  service: number | null
  name: string
  staffMember: number | null
  /** Null while the price of a range or a product is not typed. */
  listCents: number | null
  /** The price range of a service: its final price is typed. */
  range: { min: number; max: number } | null
  /** A service's price list today, for "w cenniku: X zł" next to another price (FIX-3). */
  catalog: { min: number; max: number | null } | null
  vatRate: '23' | '8'
  free: boolean
  /** A discount typed by hand; null follows the client's discount. */
  discountCents: number | null
  purchaseCents: number | null
  /** A voucher sold: for whom it is, a first and last name, and her client record if any. */
  recipient: string
  recipientClient: number | null
}

export type ClientDiscount = { on: boolean; servicePct: number; productPct: number }

export type PaymentState = {
  method: SaleMethodEnum
  split: boolean
  second: SaleMethodEnum
  /** The first method's part when split; half of the total when not typed. */
  firstCents: number | null
  receivedCents: number | null
  /** The voucher that pays, once its code is found. */
  voucher: VoucherInfo | null
}

export type PaymentPart = { method: SaleMethodEnum; cents: number }

/** The order of the payment chips (mockup "Rozliczenie"). */
export const CHECKOUT_METHODS: readonly SaleMethodEnum[] = [
  'cash',
  'card',
  'blik',
  'voucher',
  'transfer',
]

export type VoucherInfo = Pick<
  Voucher,
  'code' | 'kind' | 'value' | 'balance' | 'service' | 'service_name' | 'valid_until' | 'status'
>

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
    catalog: {
      min: toCents(item.catalog_price),
      max: item.catalog_price_max ? toCents(item.catalog_price_max) : null,
    },
    vatRate: item.vat_rate,
    free: false,
    discountCents: null,
    purchaseCents: null,
    recipient: '',
    recipientClient: null,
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
    catalog: { min: toCents(service.price), max: range ? range.max : null },
    vatRate: service.vat_rate ?? '23',
    free: false,
    discountCents: null,
    purchaseCents: null,
    recipient: '',
    recipientClient: null,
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
    catalog: null,
    vatRate: '23',
    free: false,
    discountCents: null,
    purchaseCents: null,
    recipient: '',
    recipientClient: null,
  }
}

export function lineDiscount(line: CheckoutLine, discount: ClientDiscount): number {
  if (line.listCents === null || line.kind === 'voucher') return 0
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

/** A typed price the price list does not give: shown with "w cenniku", never refused. */
export function offCatalog(line: CheckoutLine): boolean {
  const { catalog, listCents } = line
  if (catalog === null || listCents === null) return false
  return catalog.max === null
    ? listCents !== catalog.min
    : listCents < catalog.min || listCents > catalog.max
}

/** Lines that cannot be saved yet: a price to type, a product without a name or a service. */
export function incompleteLines(lines: readonly CheckoutLine[]): CheckoutLine[] {
  return lines.filter(
    (line) =>
      line.listCents === null ||
      (line.kind === 'product' && !line.name.trim()) ||
      (line.kind === 'service' && line.service === null) ||
      (line.kind === 'voucher' && (!line.listCents || !hasFullName(line.recipient))),
  )
}

/** What a voucher may pay: an amount voucher its balance, a service voucher the price of its
 * service, or of the dearest service not dearer than its value (the API's rule). */
export function voucherCap(
  voucher: VoucherInfo | null,
  lines: readonly CheckoutLine[],
  discount: ClientDiscount,
): number {
  if (!voucher || voucher.status !== 'active') return 0
  if (lines.some((line) => line.kind === 'voucher')) return 0
  if (voucher.kind === 'amount') return toCents(voucher.balance)
  const services = lines.filter((line) => line.kind === 'service' && !line.free)
  const same = services.filter((line) => line.service === voucher.service)
  const cheaper = services
    .filter((line) => linePrice(line, discount) <= toCents(voucher.value))
    .sort((a, b) => linePrice(b, discount) - linePrice(a, discount))
  const match = same[0] ?? cheaper[0]
  return match ? linePrice(match, discount) : 0
}

/** The client's own vouchers that can pay for something here, the first to expire first. */
export function usableVouchers<V extends VoucherInfo & Pick<Voucher, 'recipient'>>(
  vouchers: readonly V[],
  client: number | null,
  lines: readonly CheckoutLine[],
  discount: ClientDiscount,
): V[] {
  if (client === null) return []
  return vouchers
    .filter((voucher) => voucher.recipient === client && voucherCap(voucher, lines, discount) > 0)
    .sort((a, b) => a.valid_until.localeCompare(b.valid_until))
}

export function paymentParts(
  state: PaymentState,
  totalCents: number,
  voucherCents = 0,
): PaymentPart[] {
  if (totalCents <= 0) return []
  if (state.method === 'voucher') {
    const covered = Math.min(voucherCents, totalCents)
    if (covered <= 0) return []
    const rest = totalCents - covered
    const parts = [{ method: state.method, cents: covered }]
    return rest > 0 ? [...parts, { method: state.second, cents: rest }] : parts
  }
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
  /** "Wyślij podziękowanie"; only for a visit. */
  sendAfterVisit?: boolean
}

export function saleRequest(input: SaleRequestInput): SaleInputRequest {
  const { lines, discount, payment } = input
  const total = checkoutTotals(lines, discount).total
  const parts = paymentParts(payment, total, voucherCap(payment.voucher, lines, discount))
  const items = lines.map((line): SaleItemInputRequest => ({
    kind: line.kind,
    booking_item: line.bookingItem,
    service: line.bookingItem ? null : line.service,
    name: line.kind === 'product' ? line.name.trim() : undefined,
    recipient_name: line.kind === 'voucher' ? line.recipient.trim() : undefined,
    recipient: line.kind === 'voucher' ? line.recipientClient : undefined,
    staff_member: line.staffMember,
    list_price: line.listCents === null ? null : fromCents(line.listCents),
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
    voucher_code: part.method === 'voucher' ? (payment.voucher?.code ?? '') : undefined,
  }))
  return {
    booking: input.booking?.id ?? null,
    version: input.booking?.version,
    client: input.booking ? null : (input.client ?? null),
    received_by: input.receivedBy,
    items,
    payments,
    accept_warnings: input.acceptWarnings,
    ...(input.booking && input.sendAfterVisit === false ? { send_after_visit: false } : {}),
  }
}

/** A typed amount ("120,5" or 120.5) in grosze; null for an empty field. */
/** "Wyślij podziękowanie" for the API: nothing when it is not offered or cannot go anyway, so the
 * visit keeps the real reason instead of "unticked at checkout". */
export function sendAfterVisit(
  draft: Pick<Draft, 'send_after_visit' | 'after_visit_problem'> | undefined,
  ticked: boolean,
): boolean | undefined {
  return draft?.send_after_visit && !draft.after_visit_problem ? ticked : undefined
}

export function centsOf(value: string | number): number | null {
  if (value === '' || Number.isNaN(Number(value))) return null
  return Math.round(Number(value) * 100)
}

/** A voucher sold: its value is typed, it takes no discount. */
export function voucherLine(): CheckoutLine {
  return { ...productLine(), kind: 'voucher' }
}
