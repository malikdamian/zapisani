import type { StaffCost } from '../../../api/generated/model'
import { amountInputValue, parseAmount } from '../../../lib/money'

export const AMOUNT_FIELDS = ['base_salary', 'commission', 'zus', 'tax', 'other'] as const
export type AmountField = (typeof AMOUNT_FIELDS)[number]

const ZERO = '0.00'

/** The amount of a field, also when nothing was entered for the person yet. */
export function amountOf(cost: StaffCost | null, field: AmountField | 'total'): string {
  return cost?.[field] ?? ZERO
}

/** Nothing entered for the person this month, or only zeros. */
export function hasNoAmounts(cost: StaffCost | null): boolean {
  return amountOf(cost, 'total') === ZERO
}

/** What an amount input shows: empty for zero, so the filled cells stand out. */
export function cellText(amount: string): string {
  return amount === ZERO ? '' : amountInputValue(amount)
}

/** An empty cell means zero; null when the text is not an amount. */
export function parseCell(text: string): string | null {
  return text.trim() === '' ? ZERO : parseAmount(text)
}
