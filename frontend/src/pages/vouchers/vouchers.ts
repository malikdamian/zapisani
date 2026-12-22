import dayjs from 'dayjs'

import type { VoucherEvent, VoucherStatusEnum } from '../../api/generated/model'
import { APP_TIME_ZONE } from '../../lib/format'

/** A voucher sold needs a first and last name to be found by at checkout (FIX-4). */
export function hasFullName(name: string): boolean {
  return name.trim().split(/\s+/).length >= 2
}

/** "K7P4M2XQ" → "K7P4 M2XQ", as printed; other codes stay as they are. */
export function formatCode(code: string): string {
  return code.length === 8 ? `${code.slice(0, 4)} ${code.slice(4)}` : code
}

/** What people type: spaces and dashes are only for reading (the API ignores them too). */
export function normaliseCode(text: string): string {
  return text.replace(/[\s-]/g, '').toUpperCase()
}

export const STATUS_COLOR: Record<VoucherStatusEnum, string> = {
  active: 'teal',
  used: 'gray',
  expired: 'yellow',
  voided: 'red',
}

/** The day a new voucher is valid until, from the salon's setting. */
export function defaultValidUntil(today: string, months: number): string {
  return dayjs(today).add(months, 'month').format('YYYY-MM-DD')
}

/** Ends within `days` days, so the list marks it (mockup "Vouchery"). */
export function endsSoon(validUntil: string, today: string, days = 30): boolean {
  const end = dayjs(validUntil)
  return !end.isBefore(dayjs(today), 'day') && end.diff(dayjs(today), 'day') <= days
}

/** The amount of a history row: "+300,00 zł" or "−120,00 zł"; null when it has none. */
export function eventSign(event: VoucherEvent): '+' | '−' | null {
  if (event.amount === null) return null
  return Number(event.amount) < 0 ? '−' : '+'
}

/** Today in the salon's time zone, as "2026-12-12". */
export function todayInApp(): string {
  return dayjs().tz(APP_TIME_ZONE).format('YYYY-MM-DD')
}
