import type { BookingItem, FittingPackage } from '../../api/generated/model'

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

export type NoShowOffer = {
  /** The visit service the treatment is taken for. */
  item: number
  service: string
  name: string
  treatments: number
  /** After this one is taken. */
  left: number
}

/** The karnet that a no-show can take a treatment from, for each service of the visit. The one
 * ending first goes first, as the API orders and chooses them; only a chosen service uses one up. */
export function noShowOffers(
  items: readonly Pick<BookingItem, 'id' | 'service' | 'service_name'>[],
  packages: readonly FittingPackage[],
  chosen: readonly number[],
): NoShowOffer[] {
  const left = new Map(packages.map((item) => [item.id, item.left]))
  return items.flatMap((item) => {
    const karnet = packages.find(
      ({ id, services }) => services.includes(item.service) && (left.get(id) ?? 0) > 0,
    )
    if (!karnet) return []
    const after = (left.get(karnet.id) ?? 0) - 1
    if (chosen.includes(item.id)) left.set(karnet.id, after)
    const { name, treatments } = karnet
    return [{ item: item.id, service: item.service_name, name, treatments, left: after }]
  })
}
