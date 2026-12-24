import { describe, expect, it } from 'vitest'

import type {
  Booking,
  FieldBlock,
  ItemRecords,
  RecordValue,
  TreatmentRecord,
} from '../../../api/generated/model'
import {
  copySettings,
  mayRecord,
  orderEarlier,
  recordRequest,
  settingsLine,
  splitProducts,
  startForm,
} from './record'

const field = (id: string, fields: Partial<FieldBlock> = {}): FieldBlock => ({
  type: 'field',
  id,
  label: id,
  value: 'text',
  unit: null,
  choices: [],
  required: false,
  match: false,
  ...fields,
})
const area = field('area', { match: true })
const energy = field('energy', { value: 'number', unit: 'J/cm²' })
const cooling = field('cooling', { value: 'choice', choices: ['żel', 'powietrze'] })

const value = (id: string, text: string, fields: Partial<RecordValue> = {}): RecordValue => ({
  id,
  label: id,
  unit: null,
  value: text,
  match: id === 'area',
  ...fields,
})
const record = (id: number, values: RecordValue[], fields: Partial<TreatmentRecord> = {}) =>
  ({
    id,
    item: id,
    service: 'Laser łydki',
    starts_at: '2026-11-04T09:00:00Z',
    person: 'Basia Nowak',
    form_version: 1,
    values,
    products: '',
    reaction: 'none',
    notes: '',
    next_time: '',
    version: 1,
    ...fields,
  }) as TreatmentRecord
const legs = record(2, [value('area', 'łydki'), value('energy', '16.5', { unit: 'J/cm²' })], {
  products: 'żel, maska',
  notes: 'Skóra sucha.',
})
const armpits = record(3, [value('area', 'pachy')], { service: 'Laser pachy' })
const row = (fields: Partial<ItemRecords> = {}): ItemRecords => ({
  item: 10,
  service: 'Laser łydki',
  person: 'Basia Nowak',
  form_version: 1,
  blocks: [area, energy, cooling],
  record: null,
  last: 2,
  earlier: [armpits, legs],
  ...fields,
})

describe('startForm', () => {
  it('takes the body area of the last record of the same service and nothing more', () => {
    expect(startForm(row())).toEqual({
      values: { area: 'łydki' },
      products: [],
      reaction: '',
      notes: '',
      nextTime: '',
    })
  })

  it('leaves the area empty when the last record is of another service', () => {
    expect(startForm(row({ last: 3, earlier: [armpits] })).values).toEqual({})
  })

  it('opens a saved record', () => {
    const form = startForm(row({ record: legs }))

    expect(form.values).toEqual({ area: 'łydki', energy: '16,5' })
    expect(form.products).toEqual(['żel', 'maska'])
    expect(form.notes).toBe('Skóra sucha.')
  })
})

describe('orderEarlier', () => {
  const ids = (text?: string) => orderEarlier(row(), text).map(({ id }) => id)

  it('puts the same body area first', () => {
    expect(ids(' Łydki ')).toEqual([2, 3])
    expect(ids('pachy')).toEqual([3, 2])
  })

  it('puts the same service first when no area is given', () => {
    expect(ids()).toEqual([2, 3])
  })

  it('keeps the newest first for an area not treated before', () => {
    expect(ids('uda')).toEqual([3, 2])
  })
})

describe('copySettings', () => {
  it('fills in the settings and keeps what the previous record does not have', () => {
    expect(copySettings([area, energy, cooling], { cooling: 'żel' }, legs)).toEqual({
      area: 'łydki',
      energy: '16,5',
      cooling: 'żel',
    })
  })

  it('skips an option that is no longer on the list and a field that is gone', () => {
    const old = record(4, [value('cooling', 'lód'), value('pulse', '20')])

    expect(copySettings([area, cooling], {}, old)).toEqual({})
  })
})

describe('texts', () => {
  it('joins the settings without the body area', () => {
    expect(settingsLine(legs)).toBe('energy 16,5 J/cm²')
  })

  it('splits and joins the products', () => {
    expect(splitProducts('żel, , maska ')).toEqual(['żel', 'maska'])
    expect(recordRequest(startForm(row({ record: legs }))).products).toBe('żel, maska')
  })
})

describe('mayRecord', () => {
  const visit = (starts_at: string, status = 'confirmed', data_removed_at: string | null = null) =>
    ({
      status,
      items: [{ starts_at, ends_at: starts_at }],
      client_info: { data_removed_at },
    }) as unknown as Booking

  it('opens on the day of the visit in the time zone of the salon', () => {
    const justAfterMidnight = new Date('2026-12-23T23:30:00Z')

    expect(mayRecord(visit('2026-12-24T09:00:00Z'), justAfterMidnight)).toBe(true)
    expect(mayRecord(visit('2026-12-25T09:00:00Z'), justAfterMidnight)).toBe(false)
  })

  it("is closed after the client's data was removed", () => {
    const now = new Date('2026-12-24T12:00:00Z')

    expect(mayRecord(visit('2026-12-24T09:00:00Z', 'completed', '2026-12-24T10:00:00Z'), now)).toBe(
      false,
    )
  })

  it('is closed for a visit that did not take place', () => {
    const now = new Date('2026-12-24T12:00:00Z')

    expect(mayRecord(visit('2026-12-24T09:00:00Z', 'no_show'), now)).toBe(false)
    expect(mayRecord(visit('2026-12-24T09:00:00Z', 'completed'), now)).toBe(true)
  })
})
