import type { Service, ServiceCategory } from '../../../api/generated/model'

export type TreeCategory = { category: ServiceCategory; services: Service[] }

/** Active categories with their active services, as the profile shows them. */
export function serviceTree(categories: readonly ServiceCategory[]): TreeCategory[] {
  return categories
    .filter((category) => !category.is_archived)
    .map((category) => ({
      category,
      services: category.services.filter((service) => !service.is_archived),
    }))
    .filter(({ services }) => services.length > 0)
}

export function tickedCount(services: readonly Service[], ticked: ReadonlySet<number>): number {
  return services.filter((service) => ticked.has(service.id)).length
}

/** Ticks or unticks every service of a category; other services keep their state. */
export function tickAll(
  services: readonly Service[],
  ticked: ReadonlySet<number>,
  value: boolean,
): Set<number> {
  const next = new Set(ticked)
  for (const service of services) {
    if (value) next.add(service.id)
    else next.delete(service.id)
  }
  return next
}
