import type { FittingPackage } from '../../api/generated/model'

export type PackageOutlook = {
  left: number
  treatments: number
  /** The treatments her booked visits need, this one included. */
  needed: number
}

/**
 * What the client's karnety with this service still have, against what her visits need; null when
 * no karnet fits. The API counts the saved visits, so a visit in the form gives its services as
 * `adding`, and the ones it was saved with as `saved`.
 */
export function packageOutlook(
  packages: readonly FittingPackage[],
  service: number,
  adding: readonly number[] = [],
  saved: readonly number[] = [],
): PackageOutlook | null {
  const own = packages.filter((item) => item.services.includes(service))
  if (own.length === 0) return null
  const includes = (id: number) => own.some((item) => item.services.includes(id))
  const booked = Math.max(...own.map((item) => item.booked))
  return {
    left: own.reduce((sum, item) => sum + item.left, 0),
    treatments: own.reduce((sum, item) => sum + item.treatments, 0),
    needed: booked - saved.filter(includes).length + adding.filter(includes).length,
  }
}
