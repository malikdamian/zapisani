import { describe, expect, it } from 'vitest'

import type { Service, ServiceCategory } from '../../../api/generated/model'
import { serviceTree, tickAll, tickedCount } from './serviceTree'

function service(id: number, is_archived = false): Service {
  return {
    id,
    category: 0,
    name: `S${id}`,
    price: '1.00',
    external_id: '',
    position: 0,
    is_archived,
  }
}

function category(id: number, services: Service[], is_archived = false): ServiceCategory {
  return { id, name: `C${id}`, position: 0, is_archived, services }
}

describe('serviceTree', () => {
  it('shows active categories with active services only', () => {
    const tree = serviceTree([
      category(1, [service(1), service(2, true)]),
      category(2, [service(3)], true),
      category(3, [service(4, true)]),
    ])
    expect(tree.map(({ category, services }) => [category.id, services.map((s) => s.id)])).toEqual([
      [1, [1]],
    ])
  })
})

describe('tickAll', () => {
  it('ticks a whole category and keeps other services', () => {
    const services = [service(1), service(2)]
    const ticked = tickAll(services, new Set([9]), true)
    expect([...ticked].sort()).toEqual([1, 2, 9])
    expect(tickedCount(services, ticked)).toBe(2)
    expect([...tickAll(services, ticked, false)]).toEqual([9])
  })
})
