import { describe, expect, it } from 'vitest'

import type { CommissionRate } from '../../../api/generated/model'
import { parseTarget, plannedRates, rateHistory, ratesOn, targetKey } from './commission'

let nextId = 1
function row(
  rate: string | null,
  valid_from: string,
  target: { category?: number; service?: number } = {},
): CommissionRate {
  return {
    id: nextId++,
    staff_member: 1,
    category: target.category ?? null,
    service: target.service ?? null,
    rate,
    valid_from,
  }
}

describe('targets', () => {
  it('names and parses what a rate is for', () => {
    expect(targetKey(row('30', '2027-01-01'))).toBe('default')
    expect(targetKey(row('30', '2027-01-01', { category: 4 }))).toBe('c4')
    expect(targetKey(row('30', '2027-01-01', { service: 9 }))).toBe('s9')
    expect(parseTarget('c4')).toEqual({ category: 4, service: null })
    expect(parseTarget('s9')).toEqual({ category: null, service: 9 })
    expect(parseTarget('default')).toEqual({ category: null, service: null })
  })
})

describe('ratesOn', () => {
  const rows = [
    row('30', '2027-01-01'),
    row('32', '2027-03-01'),
    row('38', '2027-01-01', { category: 4 }),
    row(null, '2027-02-01', { category: 4 }),
    row('45', '2027-02-01', { service: 9 }),
  ]

  it('takes the latest row of each target valid on the date', () => {
    const january = ratesOn(rows, '2027-01-15')
    expect([...january.keys()]).toEqual(['default', 'c4'])
    expect(january.get('default')?.rate).toBe('30')
  })

  it('leaves out targets that follow the broader rate again', () => {
    const february = ratesOn(rows, '2027-02-01')
    expect([...february.keys()]).toEqual(['default', 's9'])
  })

  it('lists planned rows and the history', () => {
    expect(plannedRates(rows, '2027-01-15').map((item) => item.valid_from)).toEqual([
      '2027-02-01',
      '2027-02-01',
      '2027-03-01',
    ])
    expect(rateHistory(rows)[0].rate).toBe('32')
  })
})
