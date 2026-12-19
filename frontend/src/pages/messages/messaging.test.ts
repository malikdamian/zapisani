import dayjs from 'dayjs'
import { describe, expect, it } from 'vitest'

import { insertVariable, messageTime, reminderExample, sendTime } from './messaging'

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

describe('insertVariable', () => {
  it('adds a space when the variable would touch a word', () => {
    expect(insertVariable('Hej', 'imie', 3)).toEqual({ text: 'Hej {imie}', cursor: 10 })
  })

  it('puts it at the cursor and replaces the selection', () => {
    expect(insertVariable('Hej X!', 'imie', 4, 5)).toEqual({ text: 'Hej {imie}!', cursor: 10 })
    expect(insertVariable('', 'salon', 0)).toEqual({ text: '{salon}', cursor: 7 })
  })
})
