import type { Service, ServiceCategory } from '../../../api/generated/model'

/** Lower case without Polish marks, so "zel" finds "Żel" and "lak" finds "łak". */
export function searchKey(text: string): string {
  return text
    .toLocaleLowerCase('pl')
    .replaceAll('ł', 'l')
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .trim()
}

export type ShownCategory = { category: ServiceCategory; services: Service[] }

/**
 * The categories and services to show. A search matches service names and category names: a
 * matching category shows all its services ("RF" finds every RF service). While searching,
 * categories without a match are hidden.
 */
export function shownCategories(
  categories: readonly ServiceCategory[],
  search: string,
  showArchived: boolean,
): ShownCategory[] {
  const query = searchKey(search)
  return categories
    .filter((category) => showArchived || !category.is_archived)
    .map((category) => {
      const services = category.services.filter((service) => showArchived || !service.is_archived)
      if (!query || searchKey(category.name).includes(query)) return { category, services }
      return {
        category,
        services: services.filter((service) => searchKey(service.name).includes(query)),
      }
    })
    .filter(({ services }) => !query || services.length > 0)
}
/** The active people who perform each service, by name. */
export function serviceStaff(
  people: readonly {
    first_name: string
    last_name?: string
    is_active?: boolean
    services?: number[]
  }[],
): Map<number, string[]> {
  const names = new Map<number, string[]>()
  for (const person of people) {
    if (person.is_active === false) continue
    const name = [person.first_name, person.last_name].filter(Boolean).join(' ')
    for (const id of person.services ?? []) names.set(id, [...(names.get(id) ?? []), name])
  }
  return names
}
