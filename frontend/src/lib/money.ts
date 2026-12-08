/**
 * Amounts typed by people (spaces, including the non-breaking ones in "1 234,56", are ignored). The API takes and sends decimal strings ("1234.56"); calculations
 * use whole grosze, so no float rounding errors reach the user.
 */

const AMOUNT = /^\d{1,8}(?:[.,]\d{1,2})?$/

/** "1 234,5" → "1234.50"; null when the text is not an amount. */
export function parseAmount(text: string): string | null {
  const compact = text.replace(/\s/g, '')
  if (!AMOUNT.test(compact)) return null
  return fromCents(toCents(compact.replace(',', '.')))
}

export function toCents(amount: string): number {
  const [whole, fraction = ''] = amount.split('.')
  return Number(whole) * 100 + Number(fraction.padEnd(2, '0'))
}

export function fromCents(cents: number): string {
  return `${Math.floor(cents / 100)}.${String(cents % 100).padStart(2, '0')}`
}

/** "1234.50" → "1234,50", for an input field. */
export function amountInputValue(amount: string | null | undefined): string {
  return amount ? amount.replace('.', ',') : ''
}
