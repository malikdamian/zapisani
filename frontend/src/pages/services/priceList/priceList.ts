import type { Service, ServiceBulkRequest, ServiceCategory } from '../../../api/generated/model'

/** Lower case without Polish marks, so "zel" finds "Żel" and "lak" finds "łak". */
export function searchKey(text: string): string {
  return text
    .toLocaleLowerCase('pl')
    .replaceAll('ł', 'l')
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .trim()
}

/** Cennik: all services, only those a client can book online, or only the others. */
export const ONLINE_FILTERS = ['all', 'yes', 'no'] as const
export type OnlineFilter = (typeof ONLINE_FILTERS)[number]

export type ShownCategory = { category: ServiceCategory; services: Service[] }

/**
 * The categories and services to show. A search matches service names and category names: a
 * matching category shows all its services ("RF" finds every RF service). While searching,
 * categories without a match are hidden, and so they are with a filter for online booking.
 */
export function shownCategories(
  categories: readonly ServiceCategory[],
  search: string,
  showArchived: boolean,
  online: OnlineFilter = 'all',
): ShownCategory[] {
  const query = searchKey(search)
  const fits = (service: Service) =>
    (showArchived || !service.is_archived) &&
    (online === 'all' || (service.is_online_bookable ?? false) === (online === 'yes'))
  return categories
    .filter((category) => showArchived || !category.is_archived)
    .map((category) => {
      const services = category.services.filter(fits)
      if (!query || searchKey(category.name).includes(query)) return { category, services }
      return {
        category,
        services: services.filter((service) => searchKey(service.name).includes(query)),
      }
    })
    .filter(({ services }) => (!query && online === 'all') || services.length > 0)
}

/** The active people who perform each service, by name. */
export function serviceStaff(
  people: readonly {
    first_name: string
    last_name?: string
    is_active?: boolean
    services?: number[]
  }[],
): Map<number, string[]> {
  const names = new Map<number, string[]>()
  for (const person of people) {
    if (person.is_active === false) continue
    const name = [person.first_name, person.last_name].filter(Boolean).join(' ')
    for (const id of person.services ?? []) names.set(id, [...(names.get(id) ?? []), name])
  }
  return names
}

export const UNCHANGED = 'unchanged'
export const NO_STATION = 'none'
export const NO_INTERVAL = 'none'
// As on the backend.
export const MAX_RETURN_WEEKS = 52

/** The text of the field: empty, or a number the API takes. */
export function isReturnWeeks(text: string): boolean {
  const weeks = Number(text)
  return text === '' || (Number.isInteger(weeks) && weeks >= 1 && weeks <= MAX_RETURN_WEEKS)
}

/** The dialog for many services: each field keeps its value unless another one is chosen. */
export type BulkChoice = {
  vat: string
  consent: string
  station: string
  returnWeeks: string
  online: string
}

/** Only the chosen fields, as the API wants them; null when nothing is chosen. */
export function bulkChanges(choice: BulkChoice): Omit<ServiceBulkRequest, 'ids'> | null {
  const changes: Omit<ServiceBulkRequest, 'ids'> = {}
  if (choice.vat === '23' || choice.vat === '8') changes.vat_rate = choice.vat
  if (choice.consent !== UNCHANGED) changes.requires_consent = choice.consent === 'yes'
  if (choice.station !== UNCHANGED)
    changes.resource_type = choice.station === NO_STATION ? null : Number(choice.station)
  if (choice.returnWeeks !== UNCHANGED)
    changes.return_weeks = choice.returnWeeks === NO_INTERVAL ? null : Number(choice.returnWeeks)
  if (choice.online !== UNCHANGED) changes.is_online_bookable = choice.online === 'yes'
  return Object.keys(changes).length ? changes : null
}

/** Ticks all of the ids, or unticks them when every one is ticked already. */
export function toggleAll(
  selected: ReadonlySet<number>,
  ids: readonly number[],
): ReadonlySet<number> {
  const next = new Set(selected)
  const all = ids.every((id) => selected.has(id))
  for (const id of ids) {
    if (all) next.delete(id)
    else next.add(id)
  }
  return next
}

/** The ticked services that can be on the list: a tick stays while a search hides the row, but
 * not on an archived service that is no longer shown. */
export function selectedServices(
  categories: readonly ServiceCategory[],
  selected: ReadonlySet<number>,
  showArchived: boolean,
): Service[] {
  return categories
    .filter((category) => showArchived || !category.is_archived)
    .flatMap((category) => category.services)
    .filter((service) => selected.has(service.id) && (showArchived || !service.is_archived))
}
