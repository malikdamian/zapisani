import { describe, expect, it } from 'vitest'

import type { PayStep } from '../../api/generated/model'
import { agreementOn, splitSteps, stepAmount, stepDetail } from './pay'

const step = (key: PayStep['key'], amount: string, base: string | null = null, rate = null) =>
  ({ key, amount, base, rate }) as PayStep

describe('steps', () => {
  it('reads a step counted from a base', () => {
    const health = { key: 'health', amount: '373.24', base: '4147.09', rate: '9.00' } as PayStep

    expect(stepDetail(health)).toMatch(/^9% × 4\s147,09\szł$/)
    expect(stepDetail(step('net', '3605.85'))).toBe('')
  })

  it('takes the tax reduction off', () => {
    expect(stepAmount(step('tax_reduction', '300.00'))).toMatch(/^-300,00\szł$/)
    expect(stepAmount(step('net', '3605.85'))).toMatch(/^3\s605,85\szł$/)
  })

  it('splits what the person pays from what the salon adds', () => {
    const { person, salon } = splitSteps([
      step('pension_employee', '469.07'),
      step('net', '3605.85'),
      step('fgsp', '4.81'),
      step('cost', '5790.28'),
    ])

    expect(person.map((entry) => entry.key)).toEqual(['pension_employee', 'net'])
    expect(salon.map((entry) => entry.key)).toEqual(['fgsp', 'cost'])
  })
})

describe('agreementOn', () => {
  const rows = [
    { valid_from: '2026-07-01' },
    { valid_from: '2026-01-01' },
    { valid_from: '2027-01-01' },
  ]

  it('takes the latest contract from that day or before', () => {
    expect(agreementOn(rows, '2026-12-01')?.valid_from).toBe('2026-07-01')
    expect(agreementOn(rows, '2026-07-01')?.valid_from).toBe('2026-07-01')
    expect(agreementOn(rows, '2025-12-01')).toBeUndefined()
  })
})
