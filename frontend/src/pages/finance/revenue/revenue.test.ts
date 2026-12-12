import { describe, expect, it } from 'vitest'

import type { Revenue, RevenueSource, RevenueSummary } from '../../../api/generated/model'
import { defaultDate, monthParams, revenueDate, sourceOptions, sourceTotals } from './revenue'

const source = (id: number, name: string, is_archived = false): RevenueSource => ({
  id,
  name,
  is_archived,
  position: id,
  tracks_purchase_cost: false,
  is_system: false,
})

const sources = [source(1, 'Zabiegi'), source(2, 'Szkolenia', true), source(3, 'Kosmetyki')]

describe('monthParams', () => {
  it('covers the whole month and leaves archived revenue out', () => {
    expect(monthParams('2026-02')).toEqual({
      date_after: '2026-02-01',
      date_before: '2026-02-28',
      is_archived: false,
    })
  })

  it('includes archived revenue on request', () => {
    expect(monthParams('2026-11', true)).toEqual({
      date_after: '2026-11-01',
      date_before: '2026-11-30',
    })
  })
})

describe('defaultDate', () => {
  it('is today in the current month', () => {
    expect(defaultDate('2026-12', '2026-12-09')).toBe('2026-12-09')
  })

  it('is the first day of another month', () => {
    expect(defaultDate('2026-11', '2026-12-09')).toBe('2026-11-01')
  })
})

describe('sourceTotals', () => {
  const summary: RevenueSummary = {
    count: 1,
    gross_total: '300.00',
    purchase_cost_total: '0.00',
    margin_total: '0.00',
    sources: [
      {
        source_id: 2,
        count: 1,
        gross_total: '300.00',
        purchase_cost_total: '0.00',
        margin_total: '0.00',
      },
    ],
    payment_methods: [{ payment_method: 'card', count: 1, gross_total: '300.00' }],
  }

  it('lists active sources and archived ones with revenue', () => {
    expect(
      sourceTotals(sources, summary).map(({ source, totals }) => [source.id, totals?.gross_total]),
    ).toEqual([
      [1, undefined],
      [2, '300.00'],
      [3, undefined],
    ])
  })

  it('leaves out archived sources without revenue', () => {
    expect(sourceTotals(sources, undefined).map(({ source }) => source.id)).toEqual([1, 3])
  })
})

describe('sourceOptions', () => {
  it('offers active sources', () => {
    expect(sourceOptions(sources).map((option) => option.label)).toEqual(['Zabiegi', 'Kosmetyki'])
  })

  it('keeps the archived source of the revenue', () => {
    expect(sourceOptions(sources, 2).map((option) => option.value)).toEqual(['1', '2', '3'])
  })
})

describe('revenueDate', () => {
  const revenue = (date: string, is_whole_month: boolean) => ({ date, is_whole_month }) as Revenue

  it('shows the day', () => {
    expect(revenueDate(revenue('2026-11-10', false))).toBe('10.11.2026')
  })

  it('shows the month of a whole-month entry', () => {
    expect(revenueDate(revenue('2026-11-01', true))).toBe('listopad 2026')
  })
})
