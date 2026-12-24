import { describe, expect, it } from 'vitest'

import type { Booking, SignedForm } from '../../../api/generated/model'
import { givenAnswers, isSigningDay, tickedStatements } from './formState'

const visit = (status: Booking['status'], starts_at: string) =>
  ({ status, items: [{ starts_at, ends_at: starts_at }] }) as unknown as Booking

describe('isSigningDay', () => {
  it('is the day of the visit in the salon', () => {
    const booking = visit('confirmed', '2027-03-15T23:30:00Z')

    expect(isSigningDay(booking, new Date('2027-03-15T22:30:00Z'))).toBe(false)
    expect(isSigningDay(booking, new Date('2027-03-15T23:10:00Z'))).toBe(true)
  })

  it('is over when the visit does not take place', () => {
    const now = new Date('2027-03-15T08:00:00Z')

    expect(isSigningDay(visit('cancelled_client', '2027-03-15T10:00:00Z'), now)).toBe(false)
    expect(isSigningDay(visit('completed', '2027-03-15T07:00:00Z'), now)).toBe(true)
  })
})

const form = {
  flags: ['sun'],
  content: {
    common: [
      { type: 'text', id: 'privacy', title: '', text: 'Administratorem jest salon.' },
      { type: 'statement', id: 'health_data', text: 'Zgoda', required: true, signer: 'client' },
    ],
    blocks: [
      { type: 'question', id: 'sun', text: 'Opalanie?', details: 'Kiedy?', flag: 'yes' },
      { type: 'question', id: 'coffee', text: 'Kawa?', details: null, flag: null },
      { type: 'question', id: 'skipped', text: 'Leki?', details: null, flag: null },
      { type: 'statement', id: 'photo', text: 'Zdjęcia', required: false, signer: 'client' },
    ],
    answers: {
      coffee: { answer: 'no', details: '' },
      sun: { answer: 'yes', details: 'Tydzień temu' },
    },
    ticked: ['health_data'],
  },
} as unknown as SignedForm

describe('a signed form', () => {
  it('gives the answers in the order of the questions, with the flagged ones marked', () => {
    expect(givenAnswers(form)).toEqual([
      {
        id: 'sun',
        question: 'Opalanie?',
        answer: 'yes',
        details: 'Tydzień temu',
        flagged: true,
      },
      { id: 'coffee', question: 'Kawa?', answer: 'no', details: '', flagged: false },
    ])
  })

  it('gives only the ticked statements', () => {
    expect(tickedStatements(form).map((block) => block.id)).toEqual(['health_data'])
  })
})
