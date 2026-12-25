import type { AddOn, ServiceCategory } from '../../../api/generated/model'

export type Fits = { categories: string[]; services: string[] }

/** What an add-on fits, in the order of the price list: whole categories, then single services. */
export function fits(addOn: Pick<AddOn, 'services'>, categories: readonly ServiceCategory[]): Fits {
  const chosen = new Set(addOn.services)
  const result: Fits = { categories: [], services: [] }
  for (const category of categories) {
    const active = category.services.filter((service) => !service.is_archived)
    const whole = active.length > 1 && active.every((service) => chosen.has(service.id))
    if (whole) result.categories.push(category.name)
    for (const service of category.services) {
      if (chosen.has(service.id) && !(whole && !service.is_archived)) {
        result.services.push(service.name)
      }
    }
  }
  return result
}

/** The first names of a long list and how many more there are. */
export function shorten(names: readonly string[], max: number): { shown: string[]; more: number } {
  // "i 1 inny" would take the place of the name itself.
  if (names.length <= max + 1) return { shown: [...names], more: 0 }
  return { shown: names.slice(0, max), more: names.length - max }
}

/** The active add-ons a service has, in the order of the list. */
export function addOnsOf<T extends Pick<AddOn, 'services' | 'is_archived'>>(
  service: number,
  addOns: readonly T[],
): T[] {
  return addOns.filter((addOn) => !addOn.is_archived && addOn.services.includes(service))
}
