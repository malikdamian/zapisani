import { describe, expect, it } from 'vitest'

import type { Service, ServiceCategory } from '../../../api/generated/model'
import {
  bulkChanges,
  NO_INTERVAL,
  NO_STATION,
  type OnlineFilter,
  searchKey,
  selectedServices,
  serviceStaff,
  shownCategories,
  toggleAll,
  UNCHANGED,
  isReturnWeeks,
} from './priceList'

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

describe('the filter for online booking', () => {
  const online = { ...service('Henna'), is_online_bookable: true }
  const list = [
    category('Brwi', [online, service('Regulacja')]),
    category('Rzęsy', [service('Lifting')]),
  ]
  const names = (filter: OnlineFilter, search = '') =>
    shownCategories(list, search, false, filter).map((item) => [
      item.category.name,
      item.services.map(({ name }) => name),
    ])

  it('shows one kind of services and only the categories that have some', () => {
    expect(names('yes')).toEqual([['Brwi', ['Henna']]])
    expect(names('no')).toEqual([
      ['Brwi', ['Regulacja']],
      ['Rzęsy', ['Lifting']],
    ])
  })

  it('works together with the search', () => {
    expect(names('no', 'brwi')).toEqual([['Brwi', ['Regulacja']]])
    expect(names('yes', 'lifting')).toEqual([])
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

describe('many services at once', () => {
  it('sends only the chosen fields', () => {
    const nothing = {
      vat: UNCHANGED,
      consent: UNCHANGED,
      station: UNCHANGED,
      returnWeeks: UNCHANGED,
      online: UNCHANGED,
    }

    expect(bulkChanges(nothing)).toBeNull()
    expect(bulkChanges({ ...nothing, vat: '23' })).toEqual({ vat_rate: '23' })
    expect(bulkChanges({ ...nothing, consent: 'no', station: NO_STATION })).toEqual({
      requires_consent: false,
      resource_type: null,
    })
    expect(bulkChanges({ ...nothing, station: '7' })).toEqual({ resource_type: 7 })
    expect(bulkChanges({ ...nothing, returnWeeks: '3' })).toEqual({ return_weeks: 3 })
    expect(bulkChanges({ ...nothing, returnWeeks: NO_INTERVAL })).toEqual({ return_weeks: null })
    expect(bulkChanges({ ...nothing, online: 'yes' })).toEqual({ is_online_bookable: true })
  })

  it('ticks a whole category, then unticks it', () => {
    const some = toggleAll(new Set([1, 9]), [1, 2])

    expect([...some].sort()).toEqual([1, 2, 9])
    expect([...toggleAll(some, [1, 2])]).toEqual([9])
  })

  it('leaves out archived services that are not shown', () => {
    const all = new Set(categories.flatMap((item) => item.services.map(({ id }) => id)))
    const names = (showArchived: boolean) =>
      selectedServices(categories, all, showArchived).map((item) => item.name)

    expect(names(false)).toEqual(['Manicure hybrydowy', 'Żel na naturalnej płytce', 'Twarz'])
    expect(names(true)).toHaveLength(5)
  })
})

it('takes 1 to 52 weeks until the next visit, or nothing', () => {
  expect(['', '1', '52'].every(isReturnWeeks)).toBe(true)
  expect(['0', '53', '60', '2.5'].some(isReturnWeeks)).toBe(false)
})
