import { describe, expect, it } from 'vitest'

import { canMove, visibleItems } from './ordering'

const items = [
  { id: 1, is_archived: false },
  { id: 2, is_archived: true },
  { id: 3, is_archived: false },
  { id: 4, is_archived: false },
]

describe('visibleItems', () => {
  it('hides archived items unless asked', () => {
    expect(visibleItems(items, false).map(({ id }) => id)).toEqual([1, 3, 4])
    expect(visibleItems(items, true)).toHaveLength(4)
  })
})

describe('canMove', () => {
  it('stops at the ends of the items with the same status', () => {
    expect(canMove(items, items[0], 'up')).toBe(false)
    expect(canMove(items, items[0], 'down')).toBe(true)
    expect(canMove(items, items[3], 'down')).toBe(false)
  })

  it('skips items of the other status', () => {
    expect(canMove(items, items[2], 'up')).toBe(true)
    expect(canMove(items, items[1], 'up')).toBe(false)
    expect(canMove(items, items[1], 'down')).toBe(false)
  })
})
