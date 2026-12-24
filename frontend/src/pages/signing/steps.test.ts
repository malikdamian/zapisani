import { describe, expect, it } from 'vitest'

import type { ClientContent, ClientForm, FormBlock } from '../../api/generated/model'
import {
  answersFrom,
  commonPart,
  type Entered,
  isMinor,
  missingStatements,
  nothingEntered,
  previousOf,
  questionsOf,
  sectionsOf,
  signRequest,
  stepsOf,
} from './steps'

const statement = (id: string, signer: 'client' | 'guardian' = 'client', required = true) =>
  ({ type: 'statement', id, text: id, required, signer }) as const satisfies FormBlock
const question = (id: string, details: string | null = null) =>
  ({ type: 'question', id, text: `${id}?`, details, flag: 'yes' }) as const satisfies FormBlock

const form = (version: number, blocks: FormBlock[], extra: Partial<ClientForm> = {}) => ({
  version,
  name: `Karta ${version}`,
  treatments: ['Laser'],
  blocks,
  previous: null,
  ...extra,
})

const content = (extra: Partial<ClientContent> = {}): ClientContent => ({
  salon: 'Salon',
  first_name: 'Natalia',
  treatments: ['Laser'],
  minor: false,
  common: [
    { type: 'text', id: 'privacy', title: null, text: 'Dane' },
    statement('health_data'),
    statement('truthful'),
    statement('guardian_health_data', 'guardian'),
  ],
  forms: [form(1, [question('pregnancy'), question('medicines', 'Jakie?'), statement('consent')])],
  ...extra,
})

const entered = (extra: Partial<Entered> = {}): Entered => ({ ...nothingEntered, ...extra })
const names = (of: ClientContent, given: Entered) =>
  stepsOf(of, given).map((step) => (step.name === 'question' ? step.question.id : step.name))

const previous = {
  signed_on: '2026-11-04',
  answers: [
    { question: 'pregnancy', answer: 'no', details: '' },
    { question: 'medicines', answer: 'yes', details: 'Euthyrox' },
  ],
} as const

describe('steps', () => {
  it('leads an adult from the consent through every question to the signature', () => {
    expect(names(content(), entered())).toEqual(['start', 'pregnancy', 'medicines', 'sign'])
  })

  it('asks for the age only without a full birth date, and stops there until the answer', () => {
    const unknown = content({ minor: null })
    expect(names(unknown, entered())).toEqual(['age'])
    expect(names(unknown, entered({ adult: true })).slice(0, 2)).toEqual(['age', 'start'])
    expect(names(unknown, entered({ adult: false })).slice(0, 3)).toEqual([
      'age',
      'guardian',
      'pregnancy',
    ])
  })

  it('takes the birth date of the card before the answer', () => {
    expect(isMinor(content({ minor: true }), entered({ adult: true }))).toBe(true)
    expect(isMinor(content({ minor: false }), entered({ adult: false }))).toBe(false)
  })

  it('puts the parent before the health questions, also with a previous form', () => {
    const minor = content({ minor: true, forms: [form(1, [question('pregnancy')], { previous })] })
    expect(names(minor, entered())).toEqual(['guardian', 'start', 'pregnancy', 'sign'])
    expect(names(minor, entered({ unchanged: true }))).toEqual(['guardian', 'start', 'sign'])
  })

  it('asks a question of two forms once', () => {
    const two = content({
      forms: [
        form(1, [question('pregnancy'), question('sun')]),
        form(2, [question('pregnancy', 'Który miesiąc?'), question('allergy')]),
      ],
    })
    expect(questionsOf(two).map((row) => row.id)).toEqual(['pregnancy', 'sun', 'allergy'])
  })

  it('asks after "nothing has changed" only what the previous form did not', () => {
    const two = content({
      forms: [
        form(1, [question('pregnancy'), question('medicines')], { previous }),
        form(2, [question('pregnancy'), question('allergy')]),
      ],
    })
    expect(names(two, entered({ unchanged: true }))).toEqual(['start', 'allergy', 'sign'])
    const [, step] = stepsOf(two, entered({ unchanged: true }))
    expect(step).toMatchObject({ number: 1, of: 1 })
  })
})

describe('previous form', () => {
  it('takes the newer answer and only questions of this form', () => {
    const older = {
      signed_on: '2026-02-01',
      answers: [
        { question: 'pregnancy', answer: 'yes', details: '' },
        { question: 'gone', answer: 'yes', details: '' },
      ],
    } as const
    const found = previousOf(
      content({
        forms: [
          form(1, [question('pregnancy'), question('medicines')], { previous }),
          form(2, [question('pregnancy')], { previous: older }),
        ],
      }),
    )
    expect(found?.signedOn).toBe('2026-11-04')
    expect(answersFrom(found!)).toEqual({
      pregnancy: { answer: 'no', details: '' },
      medicines: { answer: 'yes', details: 'Euthyrox' },
    })
  })

  it('is not there for a first form', () => {
    expect(previousOf(content())).toBeNull()
  })
})

describe('statements', () => {
  it('gives the consent about health to the parent of a client under 18', () => {
    const ids = (minor: boolean) => {
      const { health, others, guardian } = commonPart(content(), minor)
      return [health, others, guardian].map((rows) => rows.map((row) => row.id))
    }
    expect(ids(false)).toEqual([['health_data'], ['truthful'], []])
    expect(ids(true)).toEqual([[], ['truthful'], ['guardian_health_data']])
  })

  it('names only the required ones that are not ticked', () => {
    const [section] = sectionsOf(
      content({
        forms: [form(1, [statement('a'), statement('b'), statement('c', 'client', false)])],
      }),
    )
    expect(missingStatements(section.statements, ['1:a']).map((row) => row.id)).toEqual(['b'])
  })
})

describe('what is sent', () => {
  const answers = {
    pregnancy: { answer: 'no', details: 'zostało z „tak”' },
    medicines: { answer: 'yes', details: ' Euthyrox ' },
    old: { answer: 'yes', details: '' },
  } as const

  it('has only the questions of the form, with details only after "yes"', () => {
    const request = signRequest(
      content(),
      entered({ answers, ticked: ['common:health_data', 'common:truthful', '1:consent'] }),
      'png',
      'other',
    )
    expect(request).toEqual({
      adult: null,
      answers: [
        { question: 'pregnancy', answer: 'no', details: '' },
        { question: 'medicines', answer: 'yes', details: 'Euthyrox' },
      ],
      ticked: ['health_data', 'truthful', 'consent'],
      signature: 'png',
      guardian: null,
      use_previous: false,
    })
  })

  it('has the parent, and leaves out what an adult ticked before changing the age', () => {
    const request = signRequest(
      content({ minor: null }),
      entered({
        adult: false,
        ticked: ['common:health_data', 'common:guardian_health_data'],
        guardianName: ' Maria Sowa ',
        guardianRole: 'parent',
      }),
      'png',
      'parent',
    )
    expect(request).toMatchObject({
      adult: false,
      ticked: [],
      guardian: {
        name: 'Maria Sowa',
        role: 'parent',
        ticked: ['guardian_health_data'],
        signature: 'parent',
      },
    })
  })

  it('does not count a statement of two forms until both are ticked', () => {
    const two = content({
      common: [],
      forms: [form(1, [statement('consent')]), form(2, [statement('consent')])],
    })
    const ticked = (keys: string[]) => signRequest(two, entered({ ticked: keys }), '', '').ticked
    expect(ticked(['1:consent'])).toEqual([])
    expect(ticked(['1:consent', '2:consent'])).toEqual(['consent'])
  })
})
