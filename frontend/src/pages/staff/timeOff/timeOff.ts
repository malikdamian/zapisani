import dayjs from 'dayjs'

import type {
  Absence,
  Me,
  StaffMember,
  TimeOff,
  TimeOffKindEnum,
  TimeOffStatusEnum,
} from '../../../api/generated/model'
import { cellKey, type Day } from '../schedule/schedule'

export const KINDS: TimeOffKindEnum[] = ['vacation', 'sick_leave', 'other']
export const STATUSES: TimeOffStatusEnum[] = ['requested', 'approved', 'rejected', 'cancelled']

/** Days from the first to the last, both included. */
export function dayCount(first: string, last: string): number {
  return dayjs(last).diff(dayjs(first), 'day') + 1
}

/** The kind of each day off in ``days`` by cell key of the grid; null when the user may not see it. */
export function daysOffByCell(
  absences: readonly Absence[],
  days: readonly Day[],
): Map<string, TimeOffKindEnum | null> {
  const off = new Map<string, TimeOffKindEnum | null>()
  for (const row of absences) {
    for (const day of days) {
      if (row.first_day <= day.date && day.date <= row.last_day) {
        off.set(cellKey(row.staff_member, day.date), row.kind ?? null)
      }
    }
  }
  return off
}

export const plansEveryone = (me: Me) => me.permissions.includes('edit_all_schedules')

const editsOwn = (me: Me) => me.permissions.includes('edit_own_schedule')

/** The people the user may request time off for: anyone active, or only herself. */
export function requestablePeople(me: Me, people: readonly StaffMember[]): StaffMember[] {
  const active = people.filter((person) => person.is_active)
  if (plansEveryone(me)) return active
  return active.filter((person) => editsOwn(me) && person.id === me.staff_member)
}

/** Who a new request starts with: the only person, or the one chosen before in Grafik. */
export function startPerson(
  people: readonly StaffMember[],
  chosen: number | undefined,
): number | undefined {
  if (people.length === 1) return people[0].id
  return people.find((person) => person.id === chosen)?.id
}

/** Whether the user may cancel ``row`` (the backend checks it too). A person cancels her own
 * time off only until it starts. */
export function canCancel(me: Me, row: TimeOff, today: string): boolean {
  if (row.status !== 'requested' && row.status !== 'approved') return false
  if (plansEveryone(me)) return true
  return (
    editsOwn(me) &&
    me.staff_member === row.staff_member &&
    (row.status === 'requested' || row.first_day > today)
  )
}
