import dayjs from 'dayjs'
import { expect, it } from 'vitest'

import type { VisitCare } from '../../api/generated/model'
import { careRows, offersSending, toTell } from './careRows'

const entry = (care_message: number, values: Partial<VisitCare>): VisitCare => ({
  care_message,
  care_set: 'Laser',
  moment: 'before',
  days: 28,
  hours: null,
  state: 'planned',
  status: '',
  channel: 'sms',
  due_at: null,
  problem: '',
  text: 'Bez opalania.',
  can_skip: true,
  can_restore: false,
  can_send: false,
  ...values,
})

it('tells staff what the client will not get before the visit', () => {
  const care = [
    entry(1, { state: 'not_sent', problem: 'Za mało czasu.' }),
    entry(2, { moment: 'with_reminder', problem: 'Brak zgody.' }),
    entry(3, {}),
    entry(4, { state: 'skipped', problem: 'Pominięte ręcznie.' }),
    entry(5, { moment: 'after', problem: 'Brak zgody.' }),
    entry(6, { moment: 'after', state: 'not_sent', problem: 'Pora minęła.' }),
  ]

  expect(toTell(care).map((item) => item.care_message)).toEqual([1, 2])
  expect(careRows(care).map((item) => item.care_message)).toEqual([3, 4, 5, 6])
})

it('offers sending until the message is due', () => {
  const now = dayjs('2026-12-22T12:00:00Z')
  const after = entry(1, { moment: 'after', can_send: true, due_at: '2026-12-22T13:00:00Z' })

  expect(offersSending(after, now)).toBe(true)
  expect(offersSending({ ...after, due_at: '2026-12-22T12:00:00Z' }, now)).toBe(false)
  expect(offersSending({ ...after, state: 'skipped', due_at: '2026-12-22T11:00:00Z' }, now)).toBe(
    true,
  )
  expect(offersSending({ ...after, can_send: false }, now)).toBe(false)
})
