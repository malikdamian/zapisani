import { describe, expect, it } from 'vitest'

import type { CareSet } from '../../../api/generated/model'
import type { Settings } from '../messaging'
import {
  careState,
  type DraftMessage,
  errorsOf,
  keyAfterSave,
  missingSalonData,
  newMessage,
  problemsOf,
  reminderProblem,
  requestOf,
  sameMessages,
  splitAdded,
  takenByOthers,
} from './care'

const message = (values: Partial<DraftMessage> = {}): DraftMessage => ({
  ...newMessage('new-1'),
  sms_text: 'Bez sauny.',
  email_subject: 'Po zabiegu',
  email_text: 'Przez 48 godzin bez sauny.',
  ...values,
})
const set = (values: Partial<CareSet> = {}): CareSet => ({
  id: 1,
  name: 'Laser',
  services: [1],
  messages: [],
  is_active: true,
  is_example: false,
  approved_at: '2026-12-20T10:00:00Z',
  approved_by: 'Anna',
  ...values,
})
const settings = {
  reminders_enabled: true,
  reminder_timing: '24h',
  salon_phone: '',
  salon_address: 'Prosta 1',
  review_link: '',
} as Settings

describe('requestOf', () => {
  it('sends only the number that the moment uses', () => {
    expect(requestOf(message({ moment: 'before', days: 28, hours: 3 }))).toMatchObject({
      days: 28,
      hours: null,
    })
    expect(requestOf(message({ moment: 'after', days: 28, hours: 0 }))).toMatchObject({
      days: null,
      hours: 0,
    })
  })

  it('has no subject with the reminder and no id for a new message', () => {
    const request = requestOf(message({ moment: 'with_reminder' }))
    expect(request).toMatchObject({ days: null, hours: null, email_subject: '' })
    expect(request).not.toHaveProperty('id')
  })
})

describe('sameMessages', () => {
  it('ignores what is not saved', () => {
    expect(sameMessages([message({ key: 'a', days: 5 })], [message({ key: 'b' })])).toBe(true)
    expect(sameMessages([message()], [message({ hours: 3 })])).toBe(false)
    expect(sameMessages([message()], [])).toBe(false)
  })
})

describe('problemsOf', () => {
  it('accepts a complete message', () => {
    expect(problemsOf(message())).toEqual({})
    expect(problemsOf(message({ moment: 'with_reminder', email_subject: '' }))).toEqual({})
  })

  it.each([
    [{ moment: 'before', days: '' }, { days: 'days' }],
    [{ moment: 'before', days: 61 }, { days: 'days' }],
    [{ moment: 'after', hours: 73 }, { hours: 'hours' }],
    [{ sms_text: '  ' }, { sms_text: 'required' }],
    [
      { email_subject: '', email_text: '' },
      { email_subject: 'required', email_text: 'required' },
    ],
  ] as [Partial<DraftMessage>, object][])('%o', (values, problems) => {
    expect(problemsOf(message(values))).toEqual(problems)
  })
})

it('finds the errors of one message', () => {
  const fields = { 'messages.0.days': 'A', 'messages.1.sms_text': 'B', name: 'C' }
  expect(errorsOf(fields, 1)).toEqual({ sms_text: 'B' })
  expect(errorsOf(fields, 2)).toEqual({})
})

describe('keyAfterSave', () => {
  const old = message({ key: 'saved-1', id: 1 })
  const created = message({ key: 'saved-2', id: 2, sms_text: 'Nowa' })

  it('stays on the message, also when it was new', () => {
    expect(keyAfterSave(old, [old], [old, created])).toBe('saved-1')
    const typed = message({ key: 'new-1', sms_text: 'Nowa ' })
    expect(keyAfterSave(typed, [old, typed], [created, old])).toBe('saved-2')
    expect(keyAfterSave(undefined, [], [])).toBeUndefined()
  })
})

it('describes the state of a set', () => {
  expect(careState(set())).toBe('on')
  expect(careState(set({ services: [] }))).toBe('noServices')
  expect(careState(set({ is_active: false }))).toBe('off')
  expect(careState(set({ approved_at: null }))).toBe('draft')
  expect(careState(set({ approved_at: null, is_example: true }))).toBe('example')
})

it('lists services of other sets', () => {
  const own = set()
  const other = set({ id: 2, name: 'RF', services: [2, 3] })
  expect([...takenByOthers(own, [own, other])]).toEqual([
    [2, 'RF'],
    [3, 'RF'],
  ])
})

it('warns when the reminder cannot carry the advice in time', () => {
  const messages = [message({ moment: 'with_reminder' })]
  expect(reminderProblem(messages, settings)).toBeUndefined()
  expect(reminderProblem(messages, { ...settings, reminder_timing: '2h' })).toBe('late')
  expect(reminderProblem(messages, { ...settings, reminder_timing: '12h' })).toBeUndefined()
  expect(reminderProblem(messages, { ...settings, reminders_enabled: false })).toBe('off')
  expect(reminderProblem([message()], { ...settings, reminders_enabled: false })).toBeUndefined()
})

it('names the empty salon data that the texts use', () => {
  expect(missingSalonData([message()], settings)).toEqual([])
  expect(
    missingSalonData([message({ email_text: '{telefon_salonu}, {adres_salonu}' })], settings),
  ).toEqual(['telefon_salonu'])
})

it('cuts the advice from the reminder', () => {
  expect(splitAdded('Wizyta jutro. Bez kremu.', 'Bez kremu.')).toEqual({
    reminder: 'Wizyta jutro. ',
    rest: 'Bez kremu.',
  })
  expect(splitAdded('Wizyta jutro.', '')).toEqual({ reminder: 'Wizyta jutro.', rest: '' })
})
