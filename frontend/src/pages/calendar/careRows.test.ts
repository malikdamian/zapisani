import { expect, it } from 'vitest'

import type { VisitCare } from '../../api/generated/model'
import { careRows, toTell } from './careRows'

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
