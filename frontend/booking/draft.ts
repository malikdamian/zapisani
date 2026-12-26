import type { VisitRefusal } from './api/generated/model'

/** What the client types and what happens at the end of the booking. Only in memory: it is
 * personal, and the phone may be somebody else's. */
export type Draft = {
  firstName: string
  lastName: string
  phone: string
  /** Null: the field is folded. */
  note: string | null
  wantsPromotions: boolean
  /** The code on its way. ``sentAt`` is in milliseconds, for the countdown. */
  check: { id: string; phone: string; sentAt: number } | null
  /** The hour somebody else has just taken. */
  takenTime: string | null
  /** Why this visit can only be booked by phone. */
  refusal: (Pick<VisitRefusal, 'detail'> & { code: string }) | null
  /** One key for one visit: a repeated request returns the same visit. */
  request: { key: string; visit: string } | null
}

export const EMPTY_DRAFT: Draft = {
  firstName: '',
  lastName: '',
  phone: '',
  note: null,
  wantsPromotions: false,
  check: null,
  takenTime: null,
  refusal: null,
  request: null,
}

export const MAX_NOTE = 200

/** "500 555 123", "+48 500-555-123" → "+48500555123"; null when it is not a Polish number. */
export function polishPhone(typed: string): string | null {
  const digits = typed.replace(/\D/g, '').replace(/^(00)?48(?=\d{9}$)/, '')
  return digits.length === 9 ? `+48${digits}` : null
}

/** A random UUID. ``crypto.randomUUID`` is missing on a page without HTTPS, such as the
 * development page opened from a phone. */
export function newKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6] & 0x0f) | 0x40
  bytes[8] = (bytes[8] & 0x3f) | 0x80
  const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, '0')).join('')
  return hex.replace(/^(.{8})(.{4})(.{4})(.{4})/, '$1-$2-$3-$4-')
}
