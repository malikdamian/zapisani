import { describe, expect, it } from 'vitest'

import type { VoucherEvent } from '../../api/generated/model'
import {
  defaultValidUntil,
  endsSoon,
  eventSign,
  formatCode,
  normaliseCode,
  hasFullName,
} from './vouchers'

describe('codes', () => {
  it('prints eight characters in two groups and reads them back', () => {
    expect(formatCode('K7P4M2XQ')).toBe('K7P4 M2XQ')
    expect(formatCode('AB12')).toBe('AB12')
    expect(normaliseCode(' k7p4-m2xq ')).toBe('K7P4M2XQ')
  })
})

describe('dates', () => {
  it('adds the validity in months and marks vouchers that end soon', () => {
    expect(defaultValidUntil('2026-12-12', 12)).toBe('2027-12-12')
    expect(endsSoon('2027-01-08', '2026-12-12')).toBe(true)
    expect(endsSoon('2027-03-01', '2026-12-12')).toBe(false)
    expect(endsSoon('2026-12-01', '2026-12-12')).toBe(false)
  })
})

describe('eventSign', () => {
  it('shows sales as plus and uses as minus', () => {
    const event = (amount: string | null) => ({ amount }) as VoucherEvent

    expect(eventSign(event('300.00'))).toBe('+')
    expect(eventSign(event('-120.00'))).toBe('−')
    expect(eventSign(event(null))).toBeNull()
  })
})

describe('hasFullName', () => {
  it('needs a first and a last name', () => {
    expect(hasFullName(' Anna  Kowalska ')).toBe(true)
    expect(hasFullName('Anna')).toBe(false)
    expect(hasFullName('  ')).toBe(false)
  })
})
