import { describe, expect, it } from 'vitest'

import { apiParams, filtersToSearchParams, parseFilters, shiftMonth } from './filters'

const NOW = new Date('2026-12-31T23:30:00Z') // already January 1st in Warsaw

describe('parseFilters', () => {
  it('starts with the current month in Warsaw and no other filters', () => {
    expect(parseFilters(new URLSearchParams(), NOW)).toEqual({
      month: '2027-01',
      category: null,
      paymentMethod: null,
      search: '',
      showArchived: false,
    })
  })

  it('reads the filters back from the address', () => {
    const filters = {
      month: '2026-11',
      category: 'c:12',
      paymentMethod: 'blik' as const,
      search: 'Orlen',
      showArchived: true,
    }

    expect(parseFilters(filtersToSearchParams(filters), NOW)).toEqual(filters)
  })

  it('ignores values it does not know', () => {
    const params = new URLSearchParams({ month: '2026-13', category: 'x:1', payment: 'voucher' })

    expect(parseFilters(params, NOW)).toMatchObject({
      month: '2027-01',
      category: null,
      paymentMethod: null,
    })
  })
})

describe('shiftMonth', () => {
  it('moves across years', () => {
    expect(shiftMonth('2026-12', 1)).toBe('2027-01')
    expect(shiftMonth('2026-01', -1)).toBe('2025-12')
  })
})

describe('apiParams', () => {
  const base = parseFilters(new URLSearchParams({ month: '2026-02' }), NOW)

  it('covers the whole month and hides archived expenses', () => {
    expect(apiParams(base)).toEqual({
      date_after: '2026-02-01',
      date_before: '2026-02-28',
      is_archived: false,
    })
  })

  it('sends a group or a category', () => {
    expect(apiParams({ ...base, category: 'g:3' })).toMatchObject({ group: 3 })
    expect(apiParams({ ...base, category: 'c:12' })).toMatchObject({ category: 12 })
  })

  it('sends the other filters only when set', () => {
    const params = apiParams({
      ...base,
      paymentMethod: 'cash',
      search: ' Orlen ',
      showArchived: true,
    })

    expect(params).toEqual({
      date_after: '2026-02-01',
      date_before: '2026-02-28',
      payment_method: 'cash',
      search: 'Orlen',
    })
  })
})
