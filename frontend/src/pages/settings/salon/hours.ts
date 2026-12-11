import type {
  ClosedDay,
  OpeningHours,
  PatchedOpeningHoursRequest,
} from '../../../api/generated/model'

export type DayForm = {
  id: number
  weekday: number
  open: boolean
  opensAt: string
  closesAt: string
}

export type DayError = 'hoursRequired' | 'closeAfterOpen'

/** "08:00:00" → "08:00". */
const shortTime = (value: string | null | undefined) => (value ?? '').slice(0, 5)

export function toDayForms(rows: readonly OpeningHours[]): DayForm[] {
  return [...rows]
    .sort((a, b) => a.weekday - b.weekday)
    .map((row) => ({
      id: row.id,
      weekday: row.weekday,
      open: !row.is_closed,
      opensAt: shortTime(row.opens_at),
      closesAt: shortTime(row.closes_at),
    }))
}

/** What is wrong with a day, as the backend checks it; a closed day keeps any hours. */
export function dayError(day: DayForm): DayError | undefined {
  if (!day.open) return undefined
  if (!day.opensAt || !day.closesAt) return 'hoursRequired'
  // "HH:mm" strings compare in time order.
  if (day.opensAt >= day.closesAt) return 'closeAfterOpen'
  return undefined
}

/** The changes to send: only the days that differ from the saved ones. */
export function dayChanges(
  saved: readonly DayForm[],
  edited: readonly DayForm[],
): { id: number; data: PatchedOpeningHoursRequest }[] {
  const byId = new Map(saved.map((day) => [day.id, day]))
  return edited.flatMap((day) => {
    const before = byId.get(day.id)
    const changed =
      !before ||
      before.open !== day.open ||
      before.opensAt !== day.opensAt ||
      before.closesAt !== day.closesAt
    if (!changed) return []
    return [
      {
        id: day.id,
        data: {
          is_closed: !day.open,
          opens_at: day.opensAt || null,
          closes_at: day.closesAt || null,
        },
      },
    ]
  })
}

/** The closed days of a year, by date; archived ones only when asked. */
export function closedDaysOf(
  days: readonly ClosedDay[],
  year: number,
  showArchived: boolean,
): ClosedDay[] {
  return days
    .filter((day) => day.date.startsWith(`${year}-`) && (showArchived || !day.is_archived))
    .sort((a, b) => a.date.localeCompare(b.date))
}
