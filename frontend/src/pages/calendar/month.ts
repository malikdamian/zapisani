import type { MonthDay, StaffMember, TimeOffKindEnum } from '../../api/generated/model'
import { formatClockRange } from '../../lib/format'

/** One line of a day in the month view (mockup "Miesiac"). */
export type MonthLine =
  | { kind: 'visits'; person: StaffMember; visits: number }
  | { kind: 'absent'; person: StaffMember; absence: TimeOffKindEnum | null }
  | { kind: 'hours'; person: StaffMember; hours: string }
  | { kind: 'summary'; visits: number; free: number }

/** What a day lists (DECISIONS.md "Main calendar view"): for everyone each person's visit count
 * or absence, in the order of the people; for one person her hours, visits and free time. */
export function monthLines(
  day: MonthDay,
  people: readonly StaffMember[],
  person: number | null,
): MonthLine[] {
  const lines: MonthLine[] = []
  for (const item of people) {
    if (person !== null && item.id !== person) continue
    const entry = day.people.find((row) => row.staff_member === item.id)
    if (!entry) continue
    if (entry.absent) {
      lines.push({ kind: 'absent', person: item, absence: entry.absence_kind ?? null })
    } else if (person === null) {
      lines.push({ kind: 'visits', person: item, visits: entry.visits })
    } else {
      if (entry.hours.length > 0) {
        const hours = entry.hours.map((shift) => formatClockRange(shift.start, shift.end))
        lines.push({ kind: 'hours', person: item, hours: hours.join(', ') })
      }
      lines.push({ kind: 'summary', visits: entry.visits, free: entry.free_minutes })
    }
  }
  return lines
}

/** The tag in a day's corner: a closed day's name, or null and closed when the salon does not
 * open that day. */
export function monthTag(day: MonthDay): { name: string | null; closed: boolean } {
  return { name: day.closed_day, closed: day.closed_day !== null || day.opens_at === null }
}
