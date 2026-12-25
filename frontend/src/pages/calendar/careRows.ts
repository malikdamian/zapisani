import type { VisitCare } from '../../api/generated/model'

/** Advice before the visit that no message will bring, so staff tell the client themselves. */
export function toTell(care: readonly VisitCare[]): VisitCare[] {
  return care.filter(
    (entry) =>
      entry.moment !== 'after' &&
      (entry.state === 'not_sent' || (entry.state === 'planned' && entry.problem !== '')),
  )
}

/** The rest: messages with their time and buttons. */
export function careRows(care: readonly VisitCare[]): VisitCare[] {
  const told = new Set(toTell(care))
  return care.filter((entry) => !told.has(entry))
}
