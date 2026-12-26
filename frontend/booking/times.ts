import dayjs from 'dayjs'

import { APP_TIME_ZONE, formatHour } from '../src/lib/format'
import type { OnlineDay, OnlineTimes } from './api/generated/model'

const iso = (day: dayjs.Dayjs) => day.format('YYYY-MM-DD')

/** "2027-01-05", "9:15" in the salon → the moment, for the API. */
export function startOf(day: string, time: string): string {
  return dayjs.tz(`${day}T${time.padStart(5, '0')}`, APP_TIME_ZONE).toISOString()
}

export function mondayOf(date: string): string {
  const day = dayjs(date)
  return iso(day.subtract((day.day() + 6) % 7, 'day'))
}

export function addDays(date: string, days: number): string {
  return iso(dayjs(date).add(days, 'day'))
}

/** The seven days of a week with their free starts. A day the API left out has none: it has
 * passed, or it is too far ahead. */
export function weekDays(monday: string, days: OnlineDay[]): OnlineDay[] {
  const times = new Map(days.map((day) => [day.date, day.times]))
  return Array.from({ length: 7 }, (_, number) => {
    const date = addDays(monday, number)
    return { date, times: times.get(date) ?? [] }
  })
}

/** The nearest free day of a person, or of anyone. */
export function firstFreeDay(people: OnlineTimes['people'], person: number | null): string | null {
  const days = people
    .filter(({ id }) => person === null || id === person)
    .flatMap(({ first_day }) => first_day ?? [])
  return days.sort()[0] ?? null
}

export type PartOfDay = 'morning' | 'afternoon' | 'evening'

/** The hours of a day as buttons, in up to three groups. */
export function partsOfDay(times: string[]): { part: PartOfDay; hours: string[] }[] {
  const hours = times.map((time) => formatHour(time))
  const partOf = (hour: string): PartOfDay => {
    const number = Number(hour.split(':')[0])
    return number < 12 ? 'morning' : number < 17 ? 'afternoon' : 'evening'
  }
  return (['morning', 'afternoon', 'evening'] as const)
    .map((part) => ({ part, hours: hours.filter((hour) => partOf(hour) === part) }))
    .filter((group) => group.hours.length > 0)
}
