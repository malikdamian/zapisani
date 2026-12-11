import type { Station } from '../../api/generated/model'

// As on the backend: a type has 1 to 50 stations.
export const MIN_STATIONS = 1
export const MAX_STATIONS = 50

/** The stations a lower count archives: the last ones, as the backend does. */
export function stationsToArchive(stations: readonly Station[], count: number): Station[] {
  return Number.isInteger(count) && count >= MIN_STATIONS ? stations.slice(count) : []
}
