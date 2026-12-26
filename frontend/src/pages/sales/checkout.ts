import type {
  AddOn,
  Draft,
  DraftAddOn,
  DraftItem,
  Package,
  PackageOffer,
  SaleInputRequest,
  SaleItemInputRequest,
  SaleMethodEnum,
  SalePaymentInputRequest,
  Service,
  Voucher,
} from '../../api/generated/model'
import { fromCents, toCents } from '../../lib/money'
import { MAX_TREATMENTS } from '../packages/packages'
import { hasFullName } from '../vouchers/vouchers'

/** The checkout form (mockup "Rozliczenie"). Amounts are whole grosze, as in `lib/money.ts`. */

export type CheckoutLine = {
  key: string
  kind: 'service' | 'addon' | 'product' | 'voucher' | 'package'
  /** The visit's service: the line itself, or the one an add-on belongs to. */
  bookingItem: number | null
  /** The visit's add-on; null for one chosen at checkout. */
  bookingAddOn: number | null
  /** The add-on on the salon's list. */
  addOn: number | null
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
  /** A typed discount in percent of the list price, instead of an amount. */
  discountPct: number | null
  purchaseCents: number | null
  /** A voucher sold: for whom it is, a first and last name, and her client record if any. */
  recipient: string
  recipientClient: number | null
  /** Unticked: the client pays for the service although a karnet fits. */
  usePackage: boolean
  /** A karnet sold or an instalment for one; `listCents` is what is paid now. */
  karnet: KarnetSold | null
}

export type KarnetSold = {
  /** The client's karnet that the instalment is for; null for a new one. */
  id: number | null
  offer: number | null
  name: string
  services: readonly number[]
  treatments: number | null
  /** The whole price of a new one, or what is still to pay for hers. */
  dueCents: number | null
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

const EMPTY = {
  bookingAddOn: null,
  addOn: null,
  free: false,
  discountCents: null,
  discountPct: null,
  purchaseCents: null,
  recipient: '',
  recipientClient: null,
  usePackage: true,
  karnet: null,
} as const

export function linesFromDraft(draft: Draft): CheckoutLine[] {
  return draft.items.flatMap((item) => [
    itemLine(item),
    ...item.add_ons.map((addOn) => visitAddOnLine(item, addOn)),
  ])
}

function itemLine(item: DraftItem): CheckoutLine {
  return {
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
    ...EMPTY,
  }
}

type AddOnOfLine = {
  id: number
  name: string
  price: string
  catalogPrice: string
  vat: '23' | '8'
}

function addOnLine(
  key: string,
  bookingItem: number,
  bookingAddOn: number | null,
  { id, name, price, catalogPrice, vat }: AddOnOfLine,
): CheckoutLine {
  return {
    ...EMPTY,
    key,
    kind: 'addon',
    bookingItem,
    bookingAddOn,
    addOn: id,
    service: null,
    name,
    staffMember: null,
    listCents: toCents(price),
    range: null,
    catalog: { min: toCents(catalogPrice), max: null },
    vatRate: vat,
  }
}

function visitAddOnLine(item: DraftItem, addOn: DraftAddOn): CheckoutLine {
  return addOnLine(`add-on-${addOn.booking_add_on}`, item.booking_item, addOn.booking_add_on, {
    id: addOn.add_on,
    name: addOn.name,
    price: addOn.price,
    catalogPrice: addOn.catalog_price,
    vat: addOn.vat_rate,
  })
}

/** "Dodaj do zabiegu": what fits a service of the visit and is not in the checkout. One of the
 * visit that was taken off comes back as it was. */
export function addOnChoices(
  item: DraftItem,
  lines: readonly CheckoutLine[],
  list: readonly AddOn[],
): CheckoutLine[] {
  const present = new Set(
    lines
      .filter((line) => line.kind === 'addon' && line.bookingItem === item.booking_item)
      .map((line) => line.addOn),
  )
  const removed = item.add_ons.filter((addOn) => !present.has(addOn.add_on))
  const ofVisit = new Set(item.add_ons.map((addOn) => addOn.add_on))
  const fitting = list.filter(
    (addOn) =>
      !addOn.is_archived &&
      addOn.services.includes(item.service) &&
      !present.has(addOn.id) &&
      !ofVisit.has(addOn.id),
  )
  return [
    ...removed.map((addOn) => visitAddOnLine(item, addOn)),
    ...fitting.map(({ id, name, price, vat_rate }) =>
      addOnLine(`new-add-on-${item.booking_item}-${id}`, item.booking_item, null, {
        id,
        name,
        price,
        catalogPrice: price,
        vat: vat_rate ?? '23',
      }),
    ),
  ]
}

/** Puts an add-on under its service, after the ones already there. */
export function insertAddOn(lines: readonly CheckoutLine[], line: CheckoutLine): CheckoutLine[] {
  const last = lines.findLastIndex((entry) => entry.bookingItem === line.bookingItem)
  return [...lines.slice(0, last + 1), line, ...lines.slice(last + 1)]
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
    ...EMPTY,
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
    ...EMPTY,
  }
}

export function lineDiscount(line: CheckoutLine, discount: ClientDiscount): number {
  if (line.listCents === null || line.kind === 'voucher' || line.kind === 'package') return 0
  if (line.free) return line.listCents
  if (line.discountPct !== null) return percentOf(line.listCents, line.discountPct)
  if (line.discountCents !== null) return Math.min(line.discountCents, line.listCents)
  return percentOf(line.listCents, clientPercent(line, discount))
}

const percentOf = (cents: number, percent: number) =>
  Math.round((cents * Math.min(percent, 100)) / 100)

/** The client's own discount on the line, 0 when it is switched off. */
function clientPercent(line: CheckoutLine, discount: ClientDiscount): number {
  if (!discount.on) return 0
  return line.kind === 'product' ? discount.productPct : discount.servicePct
}

type TypedDiscount = Pick<CheckoutLine, 'discountCents' | 'discountPct'>

/** The other unit for the same number: "10 zł" becomes "10%" and back. The client's own discount
 * shows its percent, and going back to złoty follows it again. */
export function switchDiscountUnit(line: CheckoutLine, discount: ClientDiscount): TypedDiscount {
  const own = clientPercent(line, discount)
  if (line.discountPct === null) {
    const typed = line.discountCents === null ? own : line.discountCents / 100
    return { discountCents: null, discountPct: Math.min(typed, 100) }
  }
  return line.discountPct === own
    ? { discountCents: null, discountPct: null }
    : { discountCents: Math.round(line.discountPct * 100), discountPct: null }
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
      (line.kind === 'voucher' && (!line.listCents || !hasFullName(line.recipient))) ||
      (line.kind === 'package' && !karnetReady(line)),
  )
}

export type OwnPackage = Pick<
  Package,
  | 'id'
  | 'name'
  | 'services'
  | 'treatments'
  | 'left'
  | 'value_left'
  | 'valid_until'
  | 'status'
  | 'owed'
>

/** How a karnet pays for one service of the checkout. */
export type PackageCover = {
  /** False: it fits, but the client pays for the service. */
  ticked: boolean
  /** The client's karnet; null for one sold in this checkout, by the line `lineKey`. */
  package: number | null
  lineKey: string | null
  name: string
  treatments: number
  /** 3 in "zabieg 3 z 6". */
  number: number
  /** Treatments left after this one. */
  left: number
  cents: number
  validUntil: string | null
}

export type Covers = ReadonlyMap<string, PackageCover>

/** Which karnet pays for which service, by the line's key. The client's own go first, the one
 * ending first on top, as the API orders them; each treatment is worth what the API counts. */
export function planPackages(
  lines: readonly CheckoutLine[],
  packages: readonly OwnPackage[],
): Covers {
  const own = packages
    .filter((item) => item.status === 'active')
    .map((item) => ({
      package: item.id as number | null,
      lineKey: null as string | null,
      name: item.name,
      services: item.services,
      treatments: item.treatments,
      left: item.left,
      valueCents: toCents(item.value_left),
      validUntil: item.valid_until as string | null,
    }))
  const sold = lines.flatMap((line) => {
    const { karnet } = line
    if (!karnet || karnet.id !== null || !karnetReady(line)) return []
    const treatments = karnet.treatments ?? 0
    return [
      {
        package: null,
        lineKey: line.key,
        name: karnet.name,
        services: karnet.services,
        treatments,
        left: treatments,
        valueCents: karnet.dueCents ?? 0,
        validUntil: null,
      },
    ]
  })
  const balances = [...own, ...sold]
  const covers = new Map<string, PackageCover>()
  for (const line of lines) {
    const { service } = line
    if (line.kind !== 'service' || service === null || line.free) continue
    const balance = balances.find((item) => item.left > 0 && item.services.includes(service))
    if (!balance) continue
    const cents = Math.round(balance.valueCents / balance.left)
    covers.set(line.key, {
      ticked: line.usePackage,
      package: balance.package,
      lineKey: balance.lineKey,
      name: balance.name,
      treatments: balance.treatments,
      number: balance.treatments - balance.left + 1,
      left: balance.left - 1,
      cents,
      validUntil: balance.validUntil,
    })
    if (line.usePackage) {
      balance.left -= 1
      balance.valueCents -= cents
    }
  }
  return covers
}

/** The lines the client pays for with money or a voucher. */
export function payableLines(lines: readonly CheckoutLine[], covers: Covers): CheckoutLine[] {
  return lines.filter((line) => !covers.get(line.key)?.ticked)
}

export function coveredCents(covers: Covers): number {
  return [...covers.values()].reduce((sum, cover) => sum + (cover.ticked ? cover.cents : 0), 0)
}

/** What is left of each karnet used in the checkout, after it. */
export function leftAfter(covers: Covers): PackageCover[] {
  const last = new Map<string, PackageCover>()
  for (const cover of covers.values()) {
    if (cover.ticked) last.set(String(cover.package ?? cover.lineKey), cover)
  }
  return [...last.values()]
}

/** Karnety with money still to pay and no instalment in the checkout yet. */
export function owedPackages<P extends OwnPackage>(
  packages: readonly P[],
  lines: readonly CheckoutLine[],
): P[] {
  return packages.filter(
    (item) =>
      item.status !== 'ended' &&
      toCents(item.owed) > 0 &&
      !lines.some((line) => line.karnet?.id === item.id),
  )
}

/** The amount paid now fits the price; a new karnet has its kind, treatments and price. */
export function karnetReady(line: CheckoutLine): boolean {
  const { karnet, listCents } = line
  if (!karnet?.dueCents || !listCents || listCents > karnet.dueCents) return false
  if (karnet.id !== null) return true
  const { treatments } = karnet
  return (
    karnet.offer !== null &&
    treatments !== null &&
    treatments >= 1 &&
    treatments <= MAX_TREATMENTS &&
    karnet.dueCents >= treatments
  )
}

/** "+ Karnet": its kind is chosen in the line. */
export function newKarnetLine(): CheckoutLine {
  return {
    ...productLine(),
    kind: 'package',
    karnet: { id: null, offer: null, name: '', services: [], treatments: null, dueCents: null },
  }
}

/** The kind chosen for a new karnet, paid in full until an instalment is typed. */
export function karnetOfOffer(offer: PackageOffer): Pick<CheckoutLine, 'karnet' | 'listCents'> {
  const dueCents = toCents(offer.price)
  return {
    listCents: dueCents,
    karnet: {
      id: null,
      offer: offer.id,
      name: offer.name,
      services: offer.services,
      treatments: offer.treatments,
      dueCents,
    },
  }
}

/** "Dodaj ratę": everything still owed, until less is typed. */
export function instalmentLine(item: OwnPackage): CheckoutLine {
  const dueCents = toCents(item.owed)
  return {
    ...productLine(),
    kind: 'package',
    listCents: dueCents,
    karnet: {
      id: item.id,
      offer: null,
      name: item.name,
      services: item.services,
      treatments: item.treatments,
      dueCents,
    },
  }
}

function addOnRequest(line: CheckoutLine): Partial<SaleItemInputRequest> {
  return line.bookingAddOn === null
    ? { booking_item: line.bookingItem, add_on: line.addOn }
    : { booking_add_on: line.bookingAddOn }
}

function karnetRequest(karnet: KarnetSold): Partial<SaleItemInputRequest> {
  if (karnet.id !== null) return { package: karnet.id }
  return {
    package_offer: karnet.offer,
    treatments: karnet.treatments,
    package_price: karnet.dueCents === null ? null : fromCents(karnet.dueCents),
  }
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
  /** From `planPackages`: the services that karnety pay for. */
  covers?: Covers
  discount: ClientDiscount
  payment: PaymentState
  receivedBy: number | null
  booking?: { id: number; version: number }
  /** The visit's add-ons; those without a line were not done, so the visit loses them. */
  visitAddOns?: readonly number[]
  client?: number | null
  acceptWarnings: boolean
  /** "Wyślij podziękowanie"; only for a visit. */
  sendAfterVisit?: boolean
  /** "Wyślij zalecenia po zabiegu"; only for a visit. */
  sendCare?: boolean
}

export function saleRequest(input: SaleRequestInput): SaleInputRequest {
  const { lines, discount, payment, covers = new Map() as Covers } = input
  const payable = payableLines(lines, covers)
  const total = checkoutTotals(payable, discount).total
  const parts = paymentParts(payment, total, voucherCap(payment.voucher, payable, discount))
  const covered = (line: CheckoutLine) => covers.get(line.key)?.ticked === true
  const items = lines.map((line): SaleItemInputRequest => ({
    kind: line.kind,
    ...(line.kind === 'addon' ? addOnRequest(line) : { booking_item: line.bookingItem }),
    service: line.bookingItem ? null : line.service,
    name: line.kind === 'product' ? line.name.trim() : undefined,
    recipient_name: line.kind === 'voucher' ? line.recipient.trim() : undefined,
    recipient: line.kind === 'voucher' ? line.recipientClient : undefined,
    staff_member: line.staffMember,
    list_price: line.listCents === null || covered(line) ? null : fromCents(line.listCents),
    discount: line.free || covered(line) ? '0.00' : fromCents(lineDiscount(line, discount)),
    is_free: line.free,
    purchase_cost: line.purchaseCents === null ? null : fromCents(line.purchaseCents),
    ...(line.karnet ? karnetRequest(line.karnet) : {}),
  }))
  const karnety = lines.flatMap((line, index): SalePaymentInputRequest[] => {
    const cover = covers.get(line.key)
    if (!cover?.ticked) return []
    const from =
      cover.package === null
        ? { package_item: lines.findIndex((entry) => entry.key === cover.lineKey) }
        : { package: cover.package }
    return [{ method: 'package', item: index, ...from }]
  })
  const payments = parts.map((part): SalePaymentInputRequest => ({
    method: part.method,
    amount: fromCents(part.cents),
    cash_received:
      part.method === 'cash' && payment.receivedCents !== null
        ? fromCents(payment.receivedCents)
        : null,
    voucher_code: part.method === 'voucher' ? (payment.voucher?.code ?? '') : undefined,
  }))
  const removed = (input.visitAddOns ?? []).filter(
    (id) => !lines.some((line) => line.bookingAddOn === id),
  )
  return {
    booking: input.booking?.id ?? null,
    version: input.booking?.version,
    client: input.booking ? null : (input.client ?? null),
    received_by: input.receivedBy,
    items,
    payments: [...karnety, ...payments],
    ...(removed.length > 0 ? { removed_add_ons: removed } : {}),
    accept_warnings: input.acceptWarnings,
    ...(input.booking && input.sendAfterVisit === false ? { send_after_visit: false } : {}),
    ...(input.booking && input.sendCare === false ? { send_care: false } : {}),
  }
}

/** "Wyślij podziękowanie" for the API: nothing when it is not offered or cannot go anyway, so the
 * visit keeps the real reason instead of "unticked at checkout". */
export function sendAfterVisit(
  draft: Pick<Draft, 'send_after_visit' | 'after_visit_problem'> | undefined,
  ticked: boolean,
): boolean | undefined {
  return draft?.send_after_visit && !draft.after_visit_problem ? ticked : undefined
}

/** "Wyślij zalecenia po zabiegu" for the API, by the same rule. */
export function sendsCare(
  draft: Pick<Draft, 'send_care' | 'care_problem'> | undefined,
  ticked: boolean,
): boolean | undefined {
  return draft?.send_care && !draft.care_problem ? ticked : undefined
}

/** When the thank-you goes; ``moved``: later, because the client gets the advice first. */
export function thanksTime(
  draft: Draft,
  careTicked: boolean,
): { at: string; moved: boolean } | undefined {
  const { after_visit_at: at, after_visit_at_with_care: later } = draft
  if (sendsCare(draft, careTicked) && later) return { at: later, moved: later !== at }
  return at ? { at, moved: false } : undefined
}

/** A typed amount ("120,5" or 120.5) in grosze; null for an empty field. */
export function centsOf(value: string | number): number | null {
  if (value === '' || Number.isNaN(Number(value))) return null
  return Math.round(Number(value) * 100)
}

/** A voucher sold: its value is typed, it takes no discount. */
export function voucherLine(): CheckoutLine {
  return { ...productLine(), kind: 'voucher' }
}
