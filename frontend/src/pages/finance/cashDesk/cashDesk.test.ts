import { describe, expect, it } from 'vitest'

import {
  apiCents,
  categoryGroups,
  closePreview,
  monthOf,
  optionItems,
  typedCents,
} from './cashDesk'

describe('categoryGroups', () => {
  it('keeps the order and puts each category under its group', () => {
    const groups = categoryGroups([
      { id: 8, name: 'Środki czystości', group_name: 'Utrzymanie lokalu' },
      { id: 9, name: 'Materiały do pracy', group_name: 'Akcesoria do pracy' },
      { id: 10, name: 'Inne', group_name: 'Akcesoria do pracy' },
    ])

    expect(groups).toEqual([
      { group: 'Utrzymanie lokalu', items: [{ value: '8', label: 'Środki czystości' }] },
      {
        group: 'Akcesoria do pracy',
        items: [
          { value: '9', label: 'Materiały do pracy' },
          { value: '10', label: 'Inne' },
        ],
      },
    ])
  })
})

describe('optionItems', () => {
  const people = [{ id: 1, name: 'Anna Nowak' }]

  it('lists the options', () => {
    expect(optionItems(people)).toEqual([{ value: '1', label: 'Anna Nowak' }])
  })

  it('keeps a current choice that is no longer offered', () => {
    expect(optionItems(people, { id: 2, name: 'Ewa' })).toEqual([
      { value: '1', label: 'Anna Nowak' },
      { value: '2', label: 'Ewa' },
    ])
    expect(optionItems(people, { id: null, name: null })).toHaveLength(1)
  })
})

describe('amounts', () => {
  it('reads typed and API amounts in grosze', () => {
    expect(typedCents('1 234,5')).toBe(123450)
    expect(typedCents('0')).toBe(0)
    expect(typedCents('abc')).toBeNull()
    expect(apiCents('-30.50')).toBe(-3050)
  })
})

describe('closePreview', () => {
  it('shows the expected cash, the difference and the cash taken out', () => {
    expect(
      closePreview({ opening: 50000, cashChange: '70.00', counted: '565', left: '400' }),
    ).toEqual({ expected: 57000, difference: -500, takenOut: 16500 })
  })

  it('waits for the amounts it needs', () => {
    expect(closePreview({ opening: null, cashChange: '-30.00', counted: '100', left: '' })).toEqual(
      { expected: null, difference: null, takenOut: null },
    )
  })
})

describe('monthOf', () => {
  it('gives the first and the last day of the month', () => {
    expect(monthOf('2026-02-10')).toEqual({ date_after: '2026-02-01', date_before: '2026-02-28' })
  })
})
