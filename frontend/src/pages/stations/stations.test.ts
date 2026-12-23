import { describe, expect, it } from 'vitest'

import type { Service, ServiceCategory, Station } from '../../api/generated/model'
import { cardContent, stationPriceList, stationsToArchive } from './stations'

const stations: Station[] = [1, 2, 3].map((id) => ({
  id,
  resource_type: 7,
  name: `Manicure ${id}`,
  is_archived: false,
}))
const names = (list: Station[]) => list.map((station) => station.name)

describe('stationsToArchive', () => {
  it('takes the last stations when the count goes down', () => {
    expect(names(stationsToArchive(stations, 1))).toEqual(['Manicure 2', 'Manicure 3'])
  })

  it('takes none when the count stays or goes up', () => {
    expect(stationsToArchive(stations, 3)).toEqual([])
    expect(stationsToArchive(stations, 5)).toEqual([])
  })

  it('takes none while the count is not valid yet', () => {
    expect(stationsToArchive(stations, 0)).toEqual([])
    expect(stationsToArchive(stations, Number.NaN)).toEqual([])
  })
})

const ROOM = 7

function service(id: number, name: string, changes: Partial<Service> = {}): Service {
  return {
    id,
    category: 0,
    name,
    price: '100.00',
    external_id: '',
    position: 0,
    resource_type: ROOM,
    ...changes,
  }
}

function category(id: number, name: string, services: Service[]): ServiceCategory {
  return { id, name, position: id, services }
}

describe('stationPriceList', () => {
  const grouped = (categories: ServiceCategory[]) =>
    stationPriceList(categories, ROOM).map(({ name, services }) => [
      name,
      services.map(({ id }) => id),
    ])

  it('keeps the order and tells apart the same name in two categories', () => {
    expect(
      grouped([
        category(1, 'RF mikroigłowa', [service(11, 'TWARZ+SZYJA'), service(12, 'BRZUCH')]),
        category(2, 'Mezoterapia', [service(21, 'TWARZ+SZYJA')]),
      ]),
    ).toEqual([
      ['RF mikroigłowa', [11, 12]],
      ['Mezoterapia', [21]],
    ])
  })

  it('leaves out other stations, archived services and categories with nothing left', () => {
    expect(
      grouped([
        category(1, 'Manicure', [service(11, 'Hybryda', { resource_type: 8 })]),
        category(2, 'Masaż', [service(21, 'Twarz', { resource_type: null })]),
        category(3, 'Peelingi', [service(31, 'Stary', { is_archived: true }), service(32, 'Nowy')]),
      ]),
    ).toEqual([['Peelingi', [32]]])
  })

  it('is empty for a type without services', () => {
    expect(grouped([])).toEqual([])
  })
})

describe('cardContent', () => {
  const services = (count: number) =>
    Array.from({ length: count }, (_, index) => ({ name: `Usługa ${index}` }))
  const categories = (count: number) =>
    Array.from({ length: count }, (_, index) => category(index, `Kategoria ${index}`, []))
  const chips = (count: number) => {
    const content = cardContent(services(30), categories(count))
    return content.kind === 'categories' && [content.shown.map(({ id }) => id), content.hidden]
  }

  it('has nothing for a type without services', () => {
    expect(cardContent([], [])).toEqual({ kind: 'none' })
  })

  it('names up to 5 services and turns to categories from 6', () => {
    expect(cardContent(services(5), categories(2))).toEqual({
      kind: 'names',
      names: ['Usługa 0', 'Usługa 1', 'Usługa 2', 'Usługa 3', 'Usługa 4'],
    })
    expect(cardContent(services(6), categories(2)).kind).toBe('categories')
  })

  it('shows up to 5 categories and counts the rest', () => {
    expect(chips(5)).toEqual([[0, 1, 2, 3, 4], 0])
    expect(chips(6)).toEqual([[0, 1, 2, 3, 4], 1])
    expect(chips(22)).toEqual([[0, 1, 2, 3, 4], 17])
  })
})
