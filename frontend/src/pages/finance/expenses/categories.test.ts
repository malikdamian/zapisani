import { describe, expect, it } from 'vitest'

import type { ExpenseGroup } from '../../../api/generated/model'
import { categoryFilterOptions, categoryFormOptions, categoryNames } from './categories'

const group = (id: number, name: string, extra: Partial<ExpenseGroup> = {}): ExpenseGroup => ({
  id,
  name,
  position: id,
  is_archived: false,
  is_system: false,
  categories: [],
  ...extra,
})

const groups: ExpenseGroup[] = [
  group(1, 'Utrzymanie lokalu', {
    categories: [
      { id: 10, group: 1, name: 'Czynsz', position: 0, is_archived: false },
      { id: 11, group: 1, name: 'Woda', position: 1, is_archived: true },
    ],
  }),
  group(2, 'Marketing', {
    is_archived: true,
    categories: [{ id: 20, group: 2, name: 'Ulotki', position: 0, is_archived: false }],
  }),
  group(3, 'Pracownicy', { is_system: true }),
]

describe('categoryFormOptions', () => {
  it('offers only active categories', () => {
    expect(categoryFormOptions(groups)).toEqual([
      { group: 'Utrzymanie lokalu', items: [{ value: '10', label: 'Czynsz' }] },
    ])
  })

  it('keeps the current category of an expense', () => {
    expect(categoryFormOptions(groups, 20).map((option) => option.group)).toEqual([
      'Utrzymanie lokalu',
      'Marketing',
    ])
  })
})

describe('categoryFilterOptions', () => {
  it('offers whole groups and every category that has expenses', () => {
    const options = categoryFilterOptions(groups, {
      wholeGroup: (name) => `Cała grupa: ${name}`,
      archived: (name) => `${name} (archiwum)`,
    })

    expect(options[0]).toEqual({
      group: 'Utrzymanie lokalu',
      items: [
        { value: 'g:1', label: 'Cała grupa: Utrzymanie lokalu' },
        { value: 'c:10', label: 'Czynsz' },
        { value: 'c:11', label: 'Woda (archiwum)' },
      ],
    })
    expect(options.map((option) => option.group)).toEqual(['Utrzymanie lokalu', 'Marketing'])
  })
})

describe('categoryNames', () => {
  it('finds the group and category of an expense', () => {
    expect(categoryNames(groups).get(20)).toEqual({ group: 'Marketing', category: 'Ulotki' })
  })
})
