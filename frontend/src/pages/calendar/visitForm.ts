import dayjs from 'dayjs'

import type {
  CheckRequest,
  Me,
  Service,
  ServiceCategory,
  StaffMember,
} from '../../api/generated/model'
import { APP_TIME_ZONE } from '../../lib/format'

/** The visit form offers start times every 5 minutes (DECISIONS.md "Main calendar view"), at any
 * time of the day: one outside the opening hours gets the rule 3 warning (#170). */
const TIME_STEP = 5
const FIRST_TIME = 0
const LAST_TIME = 24 * 60

export type TimeOption = { value: string; label: string }

export function timeOptions(): TimeOption[] {
  const options: TimeOption[] = []
  for (let minutes = FIRST_TIME; minutes < LAST_TIME; minutes += TIME_STEP) {
    const hours = Math.floor(minutes / 60)
    const rest = String(minutes % 60).padStart(2, '0')
    options.push({ value: `${String(hours).padStart(2, '0')}:${rest}`, label: `${hours}:${rest}` })
  }
  return options
}

/** "2027-03-15" and "09:30" in the salon as an ISO moment, whatever the device's time zone. */
export function startsAt(day: string, time: string): string {
  return dayjs.tz(`${day}T${time}`, APP_TIME_ZONE).toISOString()
}

/** "10:45" for a visit from 9:30 lasting 75 minutes. */
export function endLabel(day: string, time: string, minutes: number): string {
  return dayjs(`${day}T${time}`).add(minutes, 'minute').format('H:mm')
}

/** Lower case without Polish letters, so "pedi" finds "Pedicure" and "zel" finds "Żel". */
export function fold(text: string): string {
  return text
    .toLocaleLowerCase('pl')
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .replace(/ł/g, 'l')
}

export type ServiceGroup = { category: ServiceCategory; services: Service[] }

/** Active services matching the search by their or their category's name, by category. */
export function serviceGroups(
  categories: readonly ServiceCategory[],
  services: readonly Service[],
  query: string,
  only?: readonly number[],
): ServiceGroup[] {
  const wanted = fold(query.trim())
  return categories
    .filter((category) => !category.is_archived)
    .map((category) => ({
      category,
      services: services.filter(
        (service) =>
          service.category === category.id &&
          !service.is_archived &&
          (only === undefined || only.includes(service.id)) &&
          (!wanted || fold(service.name).includes(wanted) || fold(category.name).includes(wanted)),
      ),
    }))
    .filter((group) => group.services.length > 0)
}

export function canBook(me: Me): boolean {
  return (
    me.permissions.includes('manage_own_bookings') || me.permissions.includes('manage_all_bookings')
  )
}

/** The people the user may book for: everyone with manage_all_bookings, otherwise herself. */
export function bookablePeople(people: readonly StaffMember[], me: Me): StaffMember[] {
  const active = people
    .filter((person) => person.is_active !== false && person.takes_bookings !== false)
    .sort((first, second) => first.position - second.position)
  if (me.permissions.includes('manage_all_bookings')) return active
  return active.filter((person) => person.id === me.staff_member)
}

export type VisitChoice = {
  service: Service | null
  person: number | null
  day: string
  time: string | null
  minutes: number | null
  resource: number | null
}

/** The body of the live check, or null while the form lacks something it needs. */
export function checkRequest(choice: VisitChoice): CheckRequest | null {
  const { service, person, day, time, minutes, resource } = choice
  if (!service || !person || !time || !minutes) return null
  return {
    items: [
      {
        service: service.id,
        staff_member: person,
        starts_at: startsAt(day, time),
        duration_minutes: minutes,
        resource,
      },
    ],
  }
}

/** First name and last name from a search for someone who is not in the base yet. */
export function nameFromSearch(query: string): { first_name: string; last_name: string } {
  if (/\d/.test(query)) return { first_name: '', last_name: '' }
  const [first = '', ...rest] = query.trim().split(/\s+/)
  return { first_name: first, last_name: rest.join(' ') }
}

export function phoneFromSearch(query: string): string {
  return query.replace(/\D/g, '').length >= 3 ? query.trim() : ''
}

/** The person a new visit starts with when no column was clicked: the logged-in person if she
 * works that day, else the first person working that day (UI review N3). */
export function defaultPerson(
  people: readonly Pick<StaffMember, 'id'>[],
  me: Pick<Me, 'staff_member'>,
  works: (person: number) => boolean,
): number | null {
  if (people.length === 1) return people[0].id
  const own = people.find((item) => item.id === me.staff_member)
  if (own && works(own.id)) return own.id
  return people.find((item) => works(item.id))?.id ?? null
}

export type MissingField = 'client' | 'service' | 'person' | 'time'

/** What the form still needs before it can be saved, in the order of the form. */
export function missingFields(filled: Record<MissingField, boolean>): MissingField[] {
  return (['client', 'service', 'person', 'time'] as const).filter((field) => !filled[field])
}

/** The nearest free starts as "HH:mm" in the salon's time zone: later than ``now``, at most
 * ``count``. */
export function nearestStarts(starts: readonly string[], now: Date, count = 5): string[] {
  return starts
    .filter((start) => new Date(start) > now)
    .slice(0, count)
    .map((start) => dayjs(start).tz(APP_TIME_ZONE).format('HH:mm'))
}
