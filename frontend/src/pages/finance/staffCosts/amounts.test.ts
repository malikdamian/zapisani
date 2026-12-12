import { describe, expect, it } from 'vitest'

import type { StaffCost } from '../../../api/generated/model'
import { amountOf, cellText, hasNoAmounts, parseCell } from './amounts'

const cost: StaffCost = {
  id: 1,
  staff_member: 2,
  month: '2026-12',
  base_salary: '4000.00',
  commission: '0.00',
  zus: '1500.50',
  tax: '0.00',
  other: '0.00',
  total: '5500.50',
  from_payroll: false,
}

describe('amountOf', () => {
  it('reads an amount, or zero when nothing was entered', () => {
    expect(amountOf(cost, 'zus')).toBe('1500.50')
    expect(amountOf(cost, 'total')).toBe('5500.50')
    expect(amountOf(null, 'base_salary')).toBe('0.00')
  })
})

describe('hasNoAmounts', () => {
  it('is true without an entry or with only zeros', () => {
    expect(hasNoAmounts(null)).toBe(true)
    expect(hasNoAmounts({ ...cost, base_salary: '0.00', zus: '0.00', total: '0.00' })).toBe(true)
    expect(hasNoAmounts(cost)).toBe(false)
  })
})

describe('cells', () => {
  it('shows zero as an empty cell and reads an empty cell as zero', () => {
    expect(cellText('0.00')).toBe('')
    expect(cellText('1500.50')).toBe('1500,50')
    expect(parseCell('  ')).toBe('0.00')
    expect(parseCell('1 234,5')).toBe('1234.50')
    expect(parseCell('-5')).toBeNull()
    expect(parseCell('abc')).toBeNull()
  })
})
