import dayjs from 'dayjs'

import type {
  Booking,
  Client,
  ClientsExportRetrieveParams,
  ClientsListOrderingItem,
  ClientsListParams,
  ClientTag,
  ConsentChannelEnum,
  ConsentPurposeEnum,
  ConsentRequest,
} from '../../api/generated/model'
import { visitStart } from '../calendar/calendar'

export const PAGE_SIZE = 50

/** How the list is sorted: by name (the default), or by the last or next visit. */
export const CLIENT_ORDERS = [
  'name',
  '-name',
  'last_visit_at',
  '-last_visit_at',
  'next_visit_at',
  '-next_visit_at',
] as const
export type ClientOrder = (typeof CLIENT_ORDERS)[number]

const ORDERING: Record<ClientOrder, ClientsListOrderingItem[] | undefined> = {
  name: undefined,
  '-name': ['-last_name', '-first_name'],
  last_visit_at: ['last_visit_at'],
  '-last_visit_at': ['-last_visit_at'],
  next_visit_at: ['next_visit_at'],
  '-next_visit_at': ['-next_visit_at'],
}

export type ClientFilters = {
  search: string
  tags: number[]
  withAlert: boolean
  /** "Bez zgody na promocje (SMS)": whom to ask (CMP-5). */
  noSmsMarketing: boolean
  archived: boolean
  page: number
  order: ClientOrder
}

export function parseFilters(params: URLSearchParams): ClientFilters {
  const page = Number(params.get('page'))
  return {
    search: params.get('search') ?? '',
    tags: params
      .getAll('tag')
      .map(Number)
      .filter((id) => Number.isInteger(id) && id > 0),
    withAlert: params.get('alert') === '1',
    noSmsMarketing: params.get('noSmsMarketing') === '1',
    archived: params.get('archived') === '1',
    page: Number.isInteger(page) && page > 1 ? page : 1,
    order: CLIENT_ORDERS.find((order) => order === params.get('order')) ?? 'name',
  }
}

export function filtersToSearchParams(filters: ClientFilters): URLSearchParams {
  const params = new URLSearchParams()
  if (filters.search) params.set('search', filters.search)
  for (const tag of filters.tags) params.append('tag', String(tag))
  if (filters.withAlert) params.set('alert', '1')
  if (filters.noSmsMarketing) params.set('noSmsMarketing', '1')
  if (filters.archived) params.set('archived', '1')
  if (filters.page > 1) params.set('page', String(filters.page))
  if (filters.order !== 'name') params.set('order', filters.order)
  return params
}

/** The list query; the export takes the same filters without the page. */
export function apiParams(filters: ClientFilters): ClientsListParams {
  return {
    search: filters.search.trim() || undefined,
    tag: filters.tags.length ? filters.tags : undefined,
    has_alert: filters.withAlert || undefined,
    sms_marketing: filters.noSmsMarketing ? false : undefined,
    is_archived: filters.archived,
    page: filters.page,
    page_size: PAGE_SIZE,
    ordering: ORDERING[filters.order],
  }
}

export function clientName(client: Pick<Client, 'first_name' | 'last_name'>): string {
  return [client.first_name, client.last_name].filter(Boolean).join(' ')
}

export const CONSENT_KINDS = [
  { channel: 'sms', purpose: 'notifications' },
  { channel: 'sms', purpose: 'marketing' },
  { channel: 'email', purpose: 'notifications' },
  { channel: 'email', purpose: 'marketing' },
] as const satisfies readonly { channel: ConsentChannelEnum; purpose: ConsentPurposeEnum }[]

export type ConsentKey = `${ConsentChannelEnum}_${ConsentPurposeEnum}`
export type ConsentValues = Record<ConsentKey, boolean>

export const consentKey = (kind: { channel: ConsentChannelEnum; purpose: ConsentPurposeEnum }) =>
  `${kind.channel}_${kind.purpose}` as ConsentKey

/** The current answers of ``client``; a new client has said yes to nothing. */
export function consentValues(client: Client | undefined): ConsentValues {
  const values = Object.fromEntries(CONSENT_KINDS.map((kind) => [consentKey(kind), false]))
  for (const consent of client?.consents ?? []) values[consentKey(consent)] = consent.granted
  return values as ConsentValues
}

/** Whether nobody has asked the client about promotions by SMS yet: a refusal is an answer too. */
export function neverAskedForPromotions(client: Pick<Client, 'consents'>): boolean {
  const consent = client.consents?.find(
    (item) => item.channel === 'sms' && item.purpose === 'marketing',
  )
  return !consent?.recorded_at
}

/** Only the answers that changed, so an untouched box records nobody's answer. */
export function changedConsents(before: ConsentValues, after: ConsentValues): ConsentRequest[] {
  return CONSENT_KINDS.filter((kind) => before[consentKey(kind)] !== after[consentKey(kind)]).map(
    (kind) => ({ ...kind, granted: after[consentKey(kind)] }),
  )
}

/** Tag names typed in the form: the ids of known tags and the names still to create. */
export function resolveTags(
  names: readonly string[],
  tags: readonly ClientTag[],
): { ids: number[]; missing: string[] } {
  const byName = new Map(tags.map((tag) => [tag.name.toLocaleLowerCase('pl'), tag.id]))
  const ids: number[] = []
  const missing: string[] = []
  for (const name of names.map((item) => item.trim()).filter(Boolean)) {
    const id = byName.get(name.toLocaleLowerCase('pl'))
    if (id === undefined) {
      if (!missing.some((item) => item.toLocaleLowerCase('pl') === name.toLocaleLowerCase('pl')))
        missing.push(name)
    } else if (!ids.includes(id)) ids.push(id)
  }
  return { ids, missing }
}

/** "14 marca" or "14 marca 1990"; empty without a day and month. */
export function birthdayLabel(client: Client): string {
  if (!client.birth_day || !client.birth_month) return ''
  const day = dayjs(new Date(2000, client.birth_month - 1, client.birth_day)).format('D MMMM')
  return client.birth_year ? `${day} ${client.birth_year}` : day
}

/** Month names for the birthday: 1 → "styczeń". */
export function monthOptions(): { value: string; label: string }[] {
  return Array.from({ length: 12 }, (_, index) => ({
    value: String(index + 1),
    label: dayjs(new Date(2000, index, 1)).format('MMMM'),
  }))
}

/** The export takes the list filters without the page. */
export function exportParams(filters: ClientFilters): ClientsExportRetrieveParams {
  const { search, tag, has_alert, sms_marketing, is_archived } = apiParams(filters)
  return { search, tag, has_alert, sms_marketing, is_archived }
}

const isOpen = (booking: Booking) =>
  booking.status === 'scheduled' || booking.status === 'confirmed'

/** A visit that started and was never closed: "Nierozliczona", as in Do rozliczenia (UX-5). */
export function isUnpaid(booking: Booking, now: Date): boolean {
  return isOpen(booking) && new Date(visitStart(booking) ?? '') < now
}

/** The card's visits (UI review C5): open visits still ahead, soonest first; the rest newest
 * first. */
export function splitVisits(
  bookings: readonly Booking[],
  now: Date,
): { upcoming: Booking[]; history: Booking[] } {
  const start = (booking: Booking) => visitStart(booking) ?? ''
  const ahead = (booking: Booking) => isOpen(booking) && !isUnpaid(booking, now)
  return {
    upcoming: bookings
      .filter(ahead)
      .sort((first, second) => start(first).localeCompare(start(second))),
    history: bookings
      .filter((booking) => !ahead(booking))
      .sort((first, second) => start(second).localeCompare(start(first))),
  }
}

/** What to type to confirm removing her data: the last name, or the first without one. */
export const nameToType = (client: Pick<Client, 'first_name' | 'last_name'>): string =>
  client.last_name || client.first_name

/** Whether the typed name is hers, without case, diacritics and extra spaces (as the backend). */
export function isTypedName(
  client: Pick<Client, 'first_name' | 'last_name'>,
  typed: string,
): boolean {
  const fold = (text: string) =>
    text
      .toLowerCase()
      .replaceAll('ł', 'l')
      .normalize('NFKD')
      .replace(/\p{M}/gu, '')
      .trim()
      .split(/\s+/)
      .join(' ')
  return fold(typed) !== '' && fold(typed) === fold(nameToType(client))
}
