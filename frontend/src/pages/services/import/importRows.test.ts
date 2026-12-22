import { describe, expect, it } from 'vitest'

import type { PriceImportRow } from '../../../api/generated/model'
import {
  defaultSelection,
  filterCounts,
  matchesFilter,
  needsStation,
  requestRows,
  rowStation,
  selectionCounts,
} from './importRows'

function row(number: number, fields: Partial<PriceImportRow> = {}): PriceImportRow {
  return {
    number,
    status: 'new',
    issues: [],
    external_id: `BM${number}`,
    category: 'Manicure',
    name: `Usługa ${number}`,
    duration_minutes: 60,
    price: '100.00',
    price_max: null,
    vat_rate: '23',
    station: '',
    resource_type: null,
    description: '',
    dropped_note: '',
    is_online_bookable: false,
    service: null,
    duplicate_of: null,
    changes: [],
    ...fields,
  }
}

const rows = [
  row(2),
  row(3, { status: 'update', service: 7, issues: ['zero_price'] }),
  row(4, { status: 'duplicate', duplicate_of: 2 }),
  row(5, { status: 'skipped', issues: ['not_a_service'] }),
  row(6, { issues: ['no_station'] }),
  row(7, { status: 'unchanged', service: 8, issues: ['no_station'] }),
]

describe('filters', () => {
  it('counts the rows of each filter', () => {
    expect(filterCounts(rows)).toEqual({
      all: 6,
      new: 2,
      update: 1,
      unchanged: 1,
      attention: 2,
      duplicate: 1,
      skipped: 1,
    })
  })

  it('does not ask to check skipped rows', () => {
    expect(matchesFilter(rows[3], 'attention')).toBe(false)
  })
})

describe('defaultSelection', () => {
  it('ticks new services only', () => {
    expect([...defaultSelection(rows)]).toEqual([2, 6])
  })

  it('ticks nothing when the same file comes a second time', () => {
    const again = rows.filter((item) => item.status === 'unchanged' || item.status === 'skipped')

    expect(defaultSelection(again).size).toBe(0)
  })

  it('counts new and changed rows separately', () => {
    expect(selectionCounts(rows, new Set([2, 3, 6]))).toEqual({ new: 2, update: 1, duplicate: 0 })
  })
})

describe('stations', () => {
  it('lets the person pick a station for rows without one', () => {
    expect(rows.map(needsStation)).toEqual([false, false, false, false, true, false])
  })

  it('uses the picked station, also when it is cleared', () => {
    const withStation = row(8, { resource_type: 3 })
    expect(rowStation(withStation, new Map())).toBe(3)
    expect(rowStation(withStation, new Map([[8, 5]]))).toBe(5)
    expect(rowStation(withStation, new Map([[8, null]]))).toBeNull()
  })
})

describe('requestRows', () => {
  it('sends the ticked rows with the picked stations', () => {
    const sent = requestRows(rows, new Set([2, 6]), new Map([[6, 9]]))
    expect(sent.map((item) => [item.external_id, item.resource_type])).toEqual([
      ['BM2', null],
      ['BM6', 9],
    ])
    expect(Object.keys(sent[0])).not.toContain('status')
  })
})
