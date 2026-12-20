import type { CSSProperties } from 'react'
import dayjs from 'dayjs'
import type { TFunction } from 'i18next'

import type { BlockOccurrence, Me, ScheduleCalendar } from '../../api/generated/model'
import { APP_TIME_ZONE, formatDayInText } from '../../lib/format'
import { personDay, toCalendarTime } from './calendar'

/** Calendar blocks: repeats, tiles and who may change them (BLK-2, ADR 010). */

export const WEEKDAYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'] as const
export type Weekday = (typeof WEEKDAYS)[number]

/** The repeat as the form shows it. ``monthly``: on the day number, on the n-th weekday, or on
 * the last weekday of the month. */
export type Repeat = {
  freq: 'none' | 'daily' | 'weekly' | 'monthly'
  weekdays: Weekday[]
  monthly: 'day' | 'nth' | 'last'
  /** The last day (YYYY-MM-DD), or null without an end. */
  until: string | null
}

export const NO_REPEAT: Repeat = { freq: 'none', weekdays: [], monthly: 'day', until: null }

/** The weekday of a salon day (YYYY-MM-DD), as in RRULE. */
export function weekdayOf(day: string): Weekday {
  return WEEKDAYS[(dayjs(day).day() + 6) % 7]
}

/** Which weekday of its month the day is: 1 to 5. */
export function nthOf(day: string): number {
  return Math.ceil(dayjs(day).date() / 7)
}

/** Whether the day is the last such weekday of its month. */
export function isLastOf(day: string): boolean {
  return dayjs(day).add(7, 'day').month() !== dayjs(day).month()
}

/** A new repeat of a kind, starting from the block's day. */
export function repeatFor(freq: Repeat['freq'], day: string, current: Repeat): Repeat {
  return {
    ...current,
    freq,
    weekdays:
      freq === 'weekly' && current.weekdays.length === 0 ? [weekdayOf(day)] : current.weekdays,
    monthly: current.monthly === 'nth' && nthOf(day) > 4 ? 'last' : current.monthly,
  }
}

/** The RRULE of the subset in ADR 010, or '' for a block that does not repeat. */
export function toRule(repeat: Repeat, day: string): string {
  const parts: string[] = []
  if (repeat.freq === 'daily') parts.push('FREQ=DAILY')
  if (repeat.freq === 'weekly') {
    const days = WEEKDAYS.filter((weekday) => repeat.weekdays.includes(weekday))
    parts.push('FREQ=WEEKLY', `BYDAY=${(days.length ? days : [weekdayOf(day)]).join(',')}`)
  }
  if (repeat.freq === 'monthly') {
    parts.push('FREQ=MONTHLY')
    if (repeat.monthly === 'day') parts.push(`BYMONTHDAY=${dayjs(day).date()}`)
    if (repeat.monthly === 'nth') parts.push(`BYDAY=${Math.min(nthOf(day), 4)}${weekdayOf(day)}`)
    if (repeat.monthly === 'last') parts.push(`BYDAY=-1${weekdayOf(day)}`)
  }
  if (parts.length === 0) return ''
  if (repeat.until) parts.push(`UNTIL=${repeat.until.replaceAll('-', '')}`)
  return parts.join(';')
}

function ruleParts(rule: string): Map<string, string> {
  return new Map(
    rule
      .split(';')
      .filter(Boolean)
      .map((part) => part.split('=') as [string, string]),
  )
}

/** The form's repeat of a stored rule. */
export function fromRule(rule: string): Repeat {
  const parts = ruleParts(rule)
  const until = parts.get('UNTIL')
  const repeat: Repeat = {
    ...NO_REPEAT,
    until: until ? `${until.slice(0, 4)}-${until.slice(4, 6)}-${until.slice(6, 8)}` : null,
  }
  const days = parts.get('BYDAY') ?? ''
  switch (parts.get('FREQ')) {
    case 'DAILY':
      return { ...repeat, freq: 'daily' }
    case 'WEEKLY':
      return { ...repeat, freq: 'weekly', weekdays: days.split(',') as Weekday[] }
    case 'MONTHLY':
      return {
        ...repeat,
        freq: 'monthly',
        monthly: parts.has('BYMONTHDAY') ? 'day' : days.startsWith('-1') ? 'last' : 'nth',
      }
    default:
      return NO_REPEAT
  }
}

/** "co miesiąc w ostatni poniedziałek, do 31 grudnia 2027", for the form and the tile. */
export function repeatText(t: TFunction, rule: string): string {
  const repeat = fromRule(rule)
  if (repeat.freq === 'none') return t('blocks.repeat.once')
  const short = (value: Weekday) => t(`blocks.weekdays.${value}`)
  let text = ''
  if (repeat.freq === 'daily') text = t('blocks.repeat.dailyText')
  if (repeat.freq === 'weekly') {
    text = t('blocks.repeat.weeklyText', { days: repeat.weekdays.map(short).join(', ') })
  }
  if (repeat.freq === 'monthly') {
    const parts = ruleParts(rule)
    const days = parts.get('BYDAY') ?? ''
    const weekday = days.slice(-2) as Weekday
    text =
      repeat.monthly === 'day'
        ? t('blocks.repeat.monthDayText', { day: parts.get('BYMONTHDAY') })
        : repeat.monthly === 'last'
          ? t('blocks.repeat.lastText', { weekday: t(`blocks.lastWeekday.${weekday}`) })
          : t('blocks.repeat.nthText', {
              nth: days.slice(0, -2),
              weekday: t(`blocks.weekdaysOn.${weekday}`),
            })
  }
  if (!repeat.until) return text
  return t('blocks.repeat.untilText', { text, date: formatDayInText(repeat.until) })
}

/** One block occurrence in one person's column. */
export type BlockEvent = {
  id: string
  start: Date
  end: Date
  resourceId: number
  block: BlockOccurrence
  title: string
}

export function isBlockEvent(event: object): event is BlockEvent {
  return 'block' in event
}

/** The salon day (YYYY-MM-DD) of a moment. */
export function salonDay(value: string): string {
  return dayjs(value).tz(APP_TIME_ZONE).format('YYYY-MM-DD')
}

/** Whether a person has the occurrence: she is named or it is for the whole team; a daily block
 * shows only on her working days (DECISIONS.md "Calendar blocks"). */
export function blockCovers(
  block: BlockOccurrence,
  person: number,
  schedule: ScheduleCalendar | undefined,
): boolean {
  if (!block.whole_team && !block.staff_members.includes(person)) return false
  if (!block.rrule.startsWith('FREQ=DAILY')) return true
  return personDay(schedule, person, salonDay(block.starts_at)).hours.length > 0
}

/** Tiles for the shown columns. An all-day block fills the grid, from ``min`` to ``max``. */
export function blockEvents(
  schedule: ScheduleCalendar | undefined,
  people: readonly number[],
  bounds?: { min: Date; max: Date },
): BlockEvent[] {
  return (schedule?.blocks ?? []).flatMap((block) =>
    people
      .filter((person) => blockCovers(block, person, schedule))
      .map((person) => {
        let start = toCalendarTime(block.starts_at)
        let end = toCalendarTime(block.ends_at)
        if (block.all_day && bounds) {
          const day = dayjs(start)
          start = day.hour(bounds.min.getHours()).minute(bounds.min.getMinutes()).toDate()
          end = day.hour(bounds.max.getHours()).minute(bounds.max.getMinutes()).toDate()
        }
        return {
          id: `block-${block.block}-${block.original_start}-${person}`,
          start,
          end,
          resourceId: person,
          block,
          title: block.title,
        }
      }),
  )
}

/** The people a member may add blocks for: everyone, only herself, or nobody. */
export function blockPeople(me: Pick<Me, 'permissions' | 'staff_member'>): 'all' | 'own' | 'none' {
  if (me.permissions.includes('edit_all_schedules')) return 'all'
  if (me.permissions.includes('edit_own_schedule') && me.staff_member !== null) return 'own'
  return 'none'
}

/** Whether the member may change or delete a block (as the API checks). */
export function mayChangeBlock(
  block: Pick<BlockOccurrence, 'whole_team' | 'staff_members'>,
  me: Pick<Me, 'permissions' | 'staff_member'>,
): boolean {
  const who = blockPeople(me)
  if (who === 'all') return true
  return (
    who === 'own' &&
    !block.whole_team &&
    block.staff_members.every((person) => person === me.staff_member)
  )
}

/** The tile's frame: hatched grey with the kind's colour as border and bar. */
export function blockStyle(event: BlockEvent): CSSProperties {
  const color = event.block.color
  return {
    background:
      'repeating-linear-gradient(135deg, var(--mantine-color-gray-1) 0 6px, var(--mantine-color-gray-2) 6px 12px)',
    border: `1px dashed ${color}`,
    borderLeft: `4px solid ${color}`,
    color: 'var(--mantine-color-text)',
  }
}
