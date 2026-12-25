import dayjs, { type Dayjs } from 'dayjs'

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

/** "Wyślij teraz": not for a message whose time has come, which goes with the next run anyway. */
export function offersSending(entry: VisitCare, now: Dayjs): boolean {
  const due =
    entry.state === 'planned' && entry.due_at !== null && !dayjs(entry.due_at).isAfter(now)
  return entry.can_send && !due
}
