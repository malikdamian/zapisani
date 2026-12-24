import type {
  Booking,
  FieldBlock,
  ItemRecords,
  RecordCreateRequest,
  SkinReactionEnum,
  TreatmentRecord,
} from '../../../api/generated/model'
import dayjs from 'dayjs'
import { APP_TIME_ZONE } from '../../../lib/format'
import { isActive } from '../calendar'
import { visitStart } from '../visitActions'

export const REACTIONS = [
  'none',
  'slight_redness',
  'strong_redness',
  'swelling',
  'other',
] as const satisfies readonly SkinReactionEnum[]

export type RecordForm = {
  values: Record<string, string>
  products: string[]
  reaction: SkinReactionEnum | ''
  notes: string
  nextTime: string
}

/** Numbers come with a dot and are typed and shown with a comma. */
export function shownValue(value: string): string {
  return /^-?\d+\.\d+$/.test(value) ? value.replace('.', ',') : value
}

export function valuesOf(record: TreatmentRecord): Record<string, string> {
  return Object.fromEntries(record.values.map(({ id, value }) => [id, shownValue(value)]))
}

export function splitProducts(text: string): string[] {
  return text
    .split(',')
    .map((name) => name.trim())
    .filter(Boolean)
}

/**
 * The saved record, or an empty form. A new one starts with the body area of the last record of
 * the same service: that is why the previous settings on the side are the right ones at once.
 */
export function startForm(row: ItemRecords): RecordForm {
  if (row.record) {
    return {
      values: valuesOf(row.record),
      products: splitProducts(row.record.products),
      reaction: row.record.reaction,
      notes: row.record.notes,
      nextTime: row.record.next_time,
    }
  }
  const last = row.earlier.find((record) => record.id === row.last)
  const area = matchField(row.blocks)
  const values: Record<string, string> = {}
  if (area && last && last.service === row.service) {
    const value = valuesOf(last)[area.id]
    if (value && fits(area, value)) values[area.id] = value
  }
  return { values, products: [], reaction: '', notes: '', nextTime: '' }
}

/** The field that tells records of one template apart, e.g. the body area. */
export function matchField(blocks: readonly FieldBlock[]): FieldBlock | undefined {
  return blocks.find((block) => block.match)
}

const key = (value: string | undefined) => (value ?? '').trim().toLocaleLowerCase('pl')

/**
 * Earlier records in the order to show them: the ones for the same body area first, the newest
 * first in each part. Without an area, the record of the same service comes first.
 */
export function orderEarlier(row: ItemRecords, area: string | undefined): TreatmentRecord[] {
  const field = matchField(row.blocks)
  const first = (record: TreatmentRecord) =>
    field && key(area)
      ? record.values.some(({ id, value }) => id === field.id && key(value) === key(area))
      : record.id === row.last
  return [...row.earlier.filter(first), ...row.earlier.filter((record) => !first(record))]
}

function fits(block: FieldBlock, value: string): boolean {
  return block.value !== 'choice' || block.choices.includes(value)
}

/** "Skopiuj z poprzedniego": only the settings. What was not set then stays as typed now. */
export function copySettings(
  blocks: readonly FieldBlock[],
  values: Record<string, string>,
  previous: TreatmentRecord,
): Record<string, string> {
  const before = valuesOf(previous)
  const copied = { ...values }
  for (const block of blocks) {
    const value = before[block.id]
    if (value && fits(block, value)) copied[block.id] = value
  }
  return copied
}

export function recordRequest(form: RecordForm): Omit<RecordCreateRequest, 'item'> {
  return {
    values: form.values,
    products: form.products.join(', '),
    reaction: form.reaction,
    notes: form.notes.trim(),
    next_time: form.nextTime.trim(),
  }
}

/** The settings of a record in one line, without the body area. */
export function settingsLine(record: TreatmentRecord): string {
  return record.values
    .filter(({ match }) => !match)
    .map(({ label, value, unit }) => [label, shownValue(value), unit].filter(Boolean).join(' '))
    .join(' · ')
}

/** From the day of the visit on, only for a visit that takes place, and not after the client's data
 * was removed (as on the backend). */
export function mayRecord(booking: Booking, now: Date = new Date()): boolean {
  const start = visitStart(booking)
  if (!start || !isActive(booking.status) || booking.client_info.data_removed_at) return false
  const day = (date: Date) => dayjs(date).tz(APP_TIME_ZONE).format('YYYY-MM-DD')
  return day(start) <= day(now)
}

export function treatmentPath(booking: number, item?: number): string {
  return `/calendar/visits/${booking}/treatment${item ? `?item=${item}` : ''}`
}
