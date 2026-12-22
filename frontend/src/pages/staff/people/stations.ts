import type { StationType } from '../../../api/generated/model'

/** The person's own stations that can be chosen: the API refuses archived ones. */
export function ownStations(
  stations: readonly number[],
  types: readonly StationType[],
): Set<number> {
  const active = types
    .filter((type) => !type.is_archived)
    .flatMap((type) => type.units.filter((unit) => !unit.is_archived))
  return new Set(active.filter((unit) => stations.includes(unit.id)).map((unit) => unit.id))
}

/** The own stations after the ones of one type, `units`, were chosen again. */
export function chooseStations(
  chosen: ReadonlySet<number>,
  units: readonly { id: number }[],
  picked: readonly number[],
): Set<number> {
  const others = [...chosen].filter((id) => !units.some((unit) => unit.id === id))
  return new Set([...others, ...picked])
}
