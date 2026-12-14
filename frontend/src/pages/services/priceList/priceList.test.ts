import { describe, expect, it } from 'vitest'

import type { Service, ServiceCategory } from '../../../api/generated/model'
import { searchKey, serviceStaff, shownCategories } from './priceList'

let nextId = 1

function service(name: string, is_archived = false): Service {
  return {
    id: nextId++,
    category: 0,
    name,
    price: '100.00',
    external_id: '',
    position: 0,
    is_archived,
  }
}

function category(name: string, services: Service[], is_archived = false): ServiceCategory {
  return { id: nextId++, name, position: 0, is_archived, services }
}

const categories = [
  category('Manicure', [service('Manicure hybrydowy'), service('Żel na naturalnej płytce')]),
  category('Mezoterapia RF', [service('Twarz'), service('Szyja', true)]),
  category('Stara', [service('Coś')], true),
]
const shown = (search: string, showArchived = false) =>
  shownCategories(categories, search, showArchived).map(({ category, services }) => [
    category.name,
    services.map((item) => item.name),
  ])

describe('searchKey', () => {
  it('ignores case and Polish marks', () => {
    expect(searchKey(' Żel ŁĄCZONY ')).toBe('zel laczony')
  })
})

describe('shownCategories', () => {
  it('hides archived categories and services unless asked', () => {
    expect(shown('')).toEqual([
      ['Manicure', ['Manicure hybrydowy', 'Żel na naturalnej płytce']],
      ['Mezoterapia RF', ['Twarz']],
    ])
    expect(shown('', true)).toHaveLength(3)
  })

  it('finds services by name, without Polish marks', () => {
    expect(shown('zel')).toEqual([['Manicure', ['Żel na naturalnej płytce']]])
  })

  it('shows every service of a category whose name matches', () => {
    expect(shown('rf')).toEqual([['Mezoterapia RF', ['Twarz']]])
  })

  it('shows nothing when nothing matches', () => {
    expect(shown('laser')).toEqual([])
  })
})

describe('serviceStaff', () => {
  it('lists the active people of each service', () => {
    const names = serviceStaff([
      { first_name: 'Ania', last_name: 'Kowal', is_active: true, services: [1, 2] },
      { first_name: 'Ola', is_active: true, services: [2] },
      { first_name: 'Ewa', is_active: false, services: [1] },
    ])
    expect([...names]).toEqual([
      [1, ['Ania Kowal']],
      [2, ['Ania Kowal', 'Ola']],
    ])
  })
})
