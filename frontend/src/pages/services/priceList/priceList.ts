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
/** How many active people perform each service. */
export function staffCounts(
  people: readonly { is_active?: boolean; services?: number[] }[],
): Map<number, number> {
  const counts = new Map<number, number>()
  for (const person of people) {
    if (person.is_active === false) continue
    for (const id of person.services ?? []) counts.set(id, (counts.get(id) ?? 0) + 1)
  }
  return counts
}
