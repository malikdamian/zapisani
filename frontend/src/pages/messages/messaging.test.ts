import dayjs from 'dayjs'
import { describe, expect, it } from 'vitest'

import {
  insertVariable,
  messageTime,
  missingData,
  reminderExample,
  sendTime,
  type Settings,
  type Template,
  variablesOf,
} from './messaging'

const QUIET = { start: '21:00:00', end: '08:00:00' }
const at = (value: string) => dayjs(value)

describe('sendTime', () => {
  it('keeps a time outside quiet hours', () => {
    expect(sendTime(at('2027-03-14T18:00'), at('2027-03-16T09:00'), QUIET)).toEqual(
      at('2027-03-14T18:00'),
    )
  })

  it('moves a night time to the morning', () => {
    expect(sendTime(at('2027-03-14T22:00'), at('2027-03-16T09:00'), QUIET)).toEqual(
      at('2027-03-15T08:00'),
    )
    expect(sendTime(at('2027-03-16T03:00'), at('2027-03-16T12:00'), QUIET)).toEqual(
      at('2027-03-16T08:00'),
    )
  })

  it('sends at 20:00 the evening before a visit that starts before 10:00', () => {
    expect(sendTime(at('2027-03-16T07:00'), at('2027-03-16T09:00'), QUIET)).toEqual(
      at('2027-03-15T20:00'),
    )
    expect(sendTime(at('2027-03-16T06:00'), at('2027-03-16T10:00'), QUIET)).toEqual(
      at('2027-03-16T08:00'),
    )
  })

  it('has no quiet hours when they start and end together', () => {
    const none = { start: '00:00:00', end: '00:00:00' }
    expect(sendTime(at('2027-03-16T03:00'), at('2027-03-16T09:00'), none)).toEqual(
      at('2027-03-16T03:00'),
    )
  })
})

describe('reminderExample', () => {
  const today = at('2027-03-10T12:00') // a Wednesday

  it.each([
    ['2h', 'pon 22.03 o 8:30', false],
    ['12h', 'pon 22.03 o 8:00', true],
    ['24h', 'nd 21.03 o 10:30', false],
    ['48h', 'sob 20.03 o 10:30', false],
    ['day_before_18', 'nd 21.03 o 18:00', false],
  ] as const)('%s', (timing, reminder, moved) => {
    const example = reminderExample(timing, QUIET, today)

    expect(messageTime(example.visit)).toBe('pon 22.03 o 10:30')
    expect(messageTime(example.reminder)).toBe(reminder)
    expect(example.moved).toBe(moved)
  })
})

describe('missingData', () => {
  const template = (kind: string, text: string, fields = {}) =>
    ({ id: 1, kind, channel: 'sms', is_enabled: true, subject: '', text, ...fields }) as Template
  const settings = (fields = {}) =>
    ({ salon_phone: '', salon_address: '', review_link: '', ...fields }) as Settings
  const templates = [
    template('after_visit', 'Opinia: {link_opinii}'),
    template('reminder', 'Telefon: {telefon_salonu}'),
    template('reminder', 'Dzień dobry!', { channel: 'email', subject: '{telefon_salonu}' }),
    template('moved', 'Telefon: {telefon_salonu}', { is_enabled: false }),
  ]

  it('lists the empty data with the templates that use it', () => {
    expect(missingData(templates, settings())).toEqual([
      { variable: 'telefon_salonu', kinds: ['reminder'] },
      { variable: 'link_opinii', kinds: ['after_visit'] },
    ])
  })

  it('needs the salon phone for the invitation only when it is switched on', () => {
    const invitation = [template('return_visit', 'Zapraszamy!')]
    expect(missingData(invitation, settings({ return_enabled: true }))).toEqual([
      { variable: 'telefon_salonu', kinds: ['return_visit'] },
    ])
    expect(missingData(invitation, settings({ return_enabled: false }))).toEqual([])
  })

  it('is empty when the data is there', () => {
    const filled = settings({ salon_phone: '512 000 111', review_link: 'g.page/r/demo' })
    expect(missingData(templates, filled)).toEqual([])
  })
})

describe('variablesOf', () => {
  it('offers the link to the visit only in messages sent before it', () => {
    const kinds = ['reminder', 'confirmation', 'after_visit', 'moved', 'cancelled', 'return_visit']
    expect(kinds.filter((kind) => variablesOf(kind).includes('link_wizyty'))).toEqual([
      'reminder',
      'confirmation',
    ])
  })
})

describe('insertVariable', () => {
  it('adds a space when the variable would touch a word', () => {
    expect(insertVariable('Hej', 'imie', 3)).toEqual({ text: 'Hej {imie}', cursor: 10 })
  })

  it('puts it at the cursor and replaces the selection', () => {
    expect(insertVariable('Hej X!', 'imie', 4, 5)).toEqual({ text: 'Hej {imie}!', cursor: 10 })
    expect(insertVariable('', 'salon', 0)).toEqual({ text: '{salon}', cursor: 7 })
  })
})
