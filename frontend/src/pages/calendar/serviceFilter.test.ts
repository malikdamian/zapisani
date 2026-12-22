import type { ComboboxItem, ComboboxItemGroup } from '@mantine/core'
import { describe, expect, it } from 'vitest'

import { serviceFilterWithOthers } from './serviceFilter'

const OTHERS = 'Wykonują inne osoby'
const options = [
  { group: 'Manicure', items: [{ value: '1', label: 'Manicure hybrydowy' }] },
  { group: OTHERS, items: [{ value: '2', label: 'Spa stóp', category: 'Pedicure' }] },
]
const search = (text: string) =>
  (
    serviceFilterWithOthers(OTHERS)({
      options,
      search: text,
      limit: Infinity,
    }) as ComboboxItemGroup<ComboboxItem>[]
  ).map((group) => [group.group, group.items.map((item) => item.value)])

describe('serviceFilterWithOthers', () => {
  it("lists only the person's services until someone searches", () => {
    expect(search('')).toEqual([['Manicure', ['1']]])
  })

  it('finds a service of another person under its own heading', () => {
    expect(search('stop')).toEqual([[OTHERS, ['2']]])
    expect(search('pedi')).toEqual([[OTHERS, ['2']]])
  })

  it('does not search in the heading', () => {
    expect(search('inne')).toEqual([])
  })
})
