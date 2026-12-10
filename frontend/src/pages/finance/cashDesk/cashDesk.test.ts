import { describe, expect, it } from 'vitest'

import { categoryGroups, optionItems } from './cashDesk'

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
