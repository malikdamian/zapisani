import type {
  Me,
  Package,
  PackageDetail,
  PackagePayment,
  PackageRefund,
  PackageStatusEnum,
  PackageUse,
} from '../../api/generated/model'

export const PACKAGE_STATUS_COLOR: Record<PackageStatusEnum, string> = {
  active: 'teal',
  used: 'gray',
  expired: 'yellow',
  ended: 'red',
}

/** Selling a karnet and taking an instalment without a visit. */
export const sellsPackages = (me: Pick<Me, 'permissions'>) =>
  me.permissions.includes('cash_desk') && me.permissions.includes('close_visits')

/** Seeing karnety; the API checks the same. */
export const readsPackages = (me: Pick<Me, 'permissions'>) =>
  me.permissions.includes('close_visits') || me.permissions.includes('view_finance')

/** Nobody pays for a karnet that was ended. */
export const owesMoney = (item: Pick<Package, 'status' | 'owed'>) =>
  item.status !== 'ended' && Number(item.owed) > 0

/** One with money still to pay stays open, also when it is used up. */
export function byState(packages: readonly Package[]) {
  const isOpen = (item: Package) => item.status === 'active' || owesMoney(item)
  return { open: packages.filter(isOpen), finished: packages.filter((item) => !isOpen(item)) }
}

/** The price of one treatment in grosze; null when the number or the price is missing. */
export function treatmentCents(priceCents: number | null, treatments: number | null) {
  return priceCents && treatments ? Math.round(priceCents / treatments) : null
}

export type PackageEvent =
  | { kind: 'use'; date: string; use: PackageUse }
  | { kind: 'payment'; date: string; payment: PackagePayment }
  | { kind: 'refund'; date: string; refund: PackageRefund }

/** Uses, payments and the refund together, newest first; on one day the treatment is above its
 * payment. */
export function packageHistory(
  detail: Pick<PackageDetail, 'uses' | 'payments' | 'refund'>,
): PackageEvent[] {
  const uses = detail.uses.map((use): PackageEvent => ({ kind: 'use', date: use.date, use }))
  const payments = detail.payments.map((payment): PackageEvent => ({
    kind: 'payment',
    date: payment.date,
    payment,
  }))
  const { refund } = detail
  // The refund ends the karnet, so nothing comes after it.
  const last: PackageEvent[] = refund ? [{ kind: 'refund', date: refund.date, refund }] : []
  return [...last, ...uses.reverse(), ...payments.reverse()].sort((a, b) =>
    b.date.localeCompare(a.date),
  )
}

export type SaleTerms = {
  treatments: number | null
  priceCents: number | null
  /** Null: the client pays the whole price now. */
  firstCents: number | null
  instalments: boolean
}

export const MAX_TREATMENTS = 100

/** What is wrong with the terms of a karnet being sold; null when it can be sold. */
export function termsProblem(terms: SaleTerms) {
  const { treatments, priceCents, firstCents, instalments } = terms
  if (!treatments || !Number.isInteger(treatments) || treatments > MAX_TREATMENTS) {
    return 'treatments'
  }
  // Every treatment has to be worth at least 0,01 zł.
  if (!priceCents || priceCents < treatments) return 'price'
  if (instalments && !firstCents) return 'first'
  if (instalments && firstCents && firstCents > priceCents) return 'firstTooHigh'
  return null
}

export type EarlierKarnet = {
  client: { id: number } | null
  /** An offer's id, or "other" with an own name and services. */
  kind: string | null
  name: string
  services: readonly string[]
  treatments: number | null
  used: number | null
  priceCents: number | null
  owedCents: number | null
  validUntil: string | null
}

export const OTHER_KIND = 'other'

export type EarlierField =
  'client' | 'kind' | 'name' | 'services' | 'treatments' | 'used' | 'price' | 'owed' | 'validUntil'

/** The fields to correct in a karnet sold before the switch-over; the API checks the same. */
export function earlierProblems(karnet: EarlierKarnet): EarlierField[] {
  const { kind, treatments, used, priceCents, owedCents } = karnet
  const other = kind === OTHER_KIND
  const wrong: Record<EarlierField, boolean> = {
    client: !karnet.client,
    kind: !kind,
    name: other && karnet.name.trim() === '',
    services: other && karnet.services.length === 0,
    treatments: !treatments || !Number.isInteger(treatments) || treatments > MAX_TREATMENTS,
    used: used === null || (treatments !== null && used >= treatments),
    // Every treatment has to be worth at least 0,01 zł.
    price: !priceCents || priceCents < (treatments ?? 0),
    owed: owedCents === null || (priceCents !== null && owedCents > priceCents),
    validUntil: !karnet.validUntil,
  }
  return (Object.keys(wrong) as EarlierField[]).filter((field) => wrong[field])
}
