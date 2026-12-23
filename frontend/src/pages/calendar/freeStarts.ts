import dayjs from 'dayjs'

import { APP_TIME_ZONE } from '../../lib/format'
import { fromMinutes, type ServiceRow, toMinutes } from './visitForm'

/** Minutes from the start of the first row to the start of each one. A row without its own time
 * starts when the one above ends. */
export function rowOffsets(rows: readonly ServiceRow[]): number[] {
  const first = rows[0]?.time ?? null
  const offsets: number[] = []
  rows.forEach((row, index) => {
    if (index === 0) offsets.push(0)
    else if (first !== null && row.time !== null) {
      offsets.push(toMinutes(row.time) - toMinutes(first))
    } else offsets.push(offsets[index - 1] + (rows[index - 1].minutes ?? 0))
  })
  return offsets
}

/** Moves the whole visit to ``start``, with its rows as far apart as they were. */
export function placeRows(rows: readonly ServiceRow[], start: string): ServiceRow[] {
  const offsets = rowOffsets(rows)
  return rows.map((row, index) => ({
    ...row,
    time: fromMinutes(toMinutes(start) + offsets[index]),
  }))
}

/** The free starts of one service of the visit, ``offset`` minutes after the visit's start. */
export type RowSlots = { offset: number; starts: readonly string[] }

/** The starts ("HH:mm" in the salon) after ``now`` at which every service of the visit fits. */
export function visitStarts(slots: readonly RowSlots[], now: Date): string[] {
  const [first, ...rest] = slots.map(
    ({ offset, starts }) =>
      new Set(starts.map((start) => dayjs(start).subtract(offset, 'minute').valueOf())),
  )
  return [...(first ?? [])]
    .filter((start) => start > now.getTime() && rest.every((other) => other.has(start)))
    .sort((one, other) => one - other)
    .map((start) => dayjs(start).tz(APP_TIME_ZONE).format('HH:mm'))
}

/** The start closest to the hour that was wanted, the first one without a wish. */
export function nearestStart(starts: readonly string[], wanted: string | null): string | null {
  const [first = null] = starts
  if (first === null || wanted === null) return first
  const away = (start: string) => Math.abs(toMinutes(start) - toMinutes(wanted))
  return starts.reduce((best, start) => (away(start) < away(best) ? start : best), first)
}

/** At most ``count`` starts spread over the day: one an hour, the full hour when it is free. */
export function spreadStarts(starts: readonly string[], count = 8): string[] {
  const byHour = new Map<string, string>()
  for (const start of starts) {
    const hour = start.slice(0, 2)
    if (!byHour.has(hour)) byHour.set(hour, start)
  }
  const hourly = [...byHour.values()]
  if (hourly.length <= count) return hourly
  const step = (hourly.length - 1) / (count - 1)
  return Array.from({ length: count }, (_, index) => hourly[Math.round(index * step)])
}
