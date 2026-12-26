import { formatWeekdayShort } from '../src/lib/format'
import type { OnlineHours } from './api/generated/model'

const short = (time: string) => time.replace(/^0/, '').slice(0, -3)

/** "pn–pt 8:00–19:00, so 9:00–15:00": neighbouring days with the same hours come together. */
export function openingHoursText(hours: OnlineHours[]): string {
  const groups: { first: number; last: number; time: string }[] = []
  for (const day of [...hours].sort((a, b) => a.weekday - b.weekday)) {
    const time = `${short(day.opens_at)}–${short(day.closes_at)}`
    const previous = groups.at(-1)
    if (previous && previous.last === day.weekday - 1 && previous.time === time) {
      previous.last = day.weekday
    } else {
      groups.push({ first: day.weekday, last: day.weekday, time })
    }
  }
  const name = (weekday: number) => formatWeekdayShort(weekday).toLocaleLowerCase('pl')
  return groups
    .map(({ first, last, time }) =>
      first === last ? `${name(first)} ${time}` : `${name(first)}–${name(last)} ${time}`,
    )
    .join(', ')
}
