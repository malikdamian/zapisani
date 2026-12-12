import { describe, expect, it } from 'vitest'

import type { ServiceRow } from '../../api/generated/model'
import { serviceLines, share, shiftPeriod } from './reports'

describe('shiftPeriod', () => {
  it('moves by months or years to the first day', () => {
    expect(shiftPeriod('2026-11-15', 'month', -1)).toBe('2026-10-01')
    expect(shiftPeriod('2026-12-01', 'month', 1)).toBe('2027-01-01')
    expect(shiftPeriod('2026-11-15', 'year', -1)).toBe('2025-01-01')
  })
})

describe('share', () => {
  it('measures against the largest value', () => {
    expect(share('50.00', ['200.00', '50.00'])).toBe(25)
    expect(share('0.00', ['0.00'])).toBe(0)
  })
})

describe('serviceLines', () => {
  const row = (name: string, category: number | null) =>
    ({ name, category, category_name: `K${category}` }) as ServiceRow
  const rows = [row('Manicure', 1), row('Pedicure', 1), row('Laser', 2)]
  const categories = [row('K1', 1), row('K2', 2)]

  it('lists services by category and folds a category into its sums', () => {
    expect(
      serviceLines(rows, categories, new Set()).map((line) => [line.kind, line.row.name]),
    ).toEqual([
      ['service', 'Manicure'],
      ['service', 'Pedicure'],
      ['service', 'Laser'],
    ])
    expect(
      serviceLines(rows, categories, new Set([1])).map((line) => [line.kind, line.row.name]),
    ).toEqual([
      ['category', 'K1'],
      ['service', 'Laser'],
    ])
  })
})
