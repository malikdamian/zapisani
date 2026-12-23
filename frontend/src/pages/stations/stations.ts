import type { ServiceCategory, Station } from '../../api/generated/model'

// As on the backend: a type has 1 to 50 stations.
export const MIN_STATIONS = 1
export const MAX_STATIONS = 50

/** The stations a lower count archives: the last ones, as the backend does. */
export function stationsToArchive(stations: readonly Station[], count: number): Station[] {
  return Number.isInteger(count) && count >= MIN_STATIONS ? stations.slice(count) : []
}

/** The price list cut down to the active services of a station type, in the same order. */
export function stationPriceList(
  categories: readonly ServiceCategory[],
  stationTypeId: number,
): ServiceCategory[] {
  return categories
    .map((category) => ({
      ...category,
      services: category.services.filter(
        (service) => service.resource_type === stationTypeId && !service.is_archived,
      ),
    }))
    .filter((category) => category.services.length > 0)
}

export const MAX_CARD_NAMES = 5
export const MAX_CARD_CATEGORIES = 5

export type CardContent =
  | { kind: 'none' }
  | { kind: 'names'; names: string[] }
  | { kind: 'categories'; shown: ServiceCategory[]; hidden: number }

/** What fits on a station type's card: a few service names, or the first categories and how many
 * are left for the panel. */
export function cardContent(
  services: readonly { name: string }[],
  categories: readonly ServiceCategory[],
): CardContent {
  if (services.length === 0) return { kind: 'none' }
  if (services.length <= MAX_CARD_NAMES)
    return { kind: 'names', names: services.map((service) => service.name) }
  const shown = categories.slice(0, MAX_CARD_CATEGORIES)
  return { kind: 'categories', shown, hidden: categories.length - shown.length }
}
