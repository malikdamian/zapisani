import type { ExpenseRequestVatRate } from '../../../api/generated/model'
import { fromCents, toCents } from '../../../lib/money'

export type VatRate = (typeof ExpenseRequestVatRate)[keyof typeof ExpenseRequestVatRate]

const PERCENT: Partial<Record<VatRate, number>> = { '23': 23, '8': 8 }

/** Whether the app calculates the net amount for this rate (otherwise it is typed in). */
export function isCalculatedRate(rate: VatRate): boolean {
  return rate in PERCENT
}

/**
 * The net amount inside a gross amount, as the backend calculates it: VAT is a percentage of
 * the net amount, so 100 zł at 23% is 81.30 net and 18.70 VAT.
 */
export function netFromGross(gross: string, rate: VatRate): string | null {
  const percent = PERCENT[rate]
  if (percent === undefined) return null
  return fromCents(Math.round((toCents(gross) * 100) / (100 + percent)))
}

export function vatAmount(gross: string, net: string): string {
  return fromCents(toCents(gross) - toCents(net))
}
