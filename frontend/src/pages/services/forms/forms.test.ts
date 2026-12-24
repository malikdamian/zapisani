import { describe, expect, it } from 'vitest'

import type {
  FormBlock,
  FormTemplate,
  QuestionBlock,
  Service,
  ServiceCategory,
  StatementBlock,
} from '../../../api/generated/model'
import {
  blocksOf,
  consentGap,
  contentOf,
  filledParts,
  formState,
  moved,
  newId,
  sameContent,
  shareQuestions,
  takenServices,
  toggleCategory,
} from './forms'

const question = (id: string, text = id): QuestionBlock => ({
  type: 'question',
  id,
  text,
  details: null,
  flag: 'yes',
})
const statement: StatementBlock = {
  type: 'statement',
  id: 'consent',
  text: 'Zgadzam się.',
  required: true,
  signer: 'client',
}
const version = (blocks: FormBlock[], number: number | null = 1) => ({
  id: 1,
  number,
  blocks,
  published_at: null,
  published_by: null,
  updated_at: '2026-12-24T10:00:00Z',
})
const template = (id: number, fields: Partial<FormTemplate> = {}): FormTemplate => ({
  id,
  kind: 'consent',
  name: `Karta ${id}`,
  services: [],
  is_example: false,
  is_archived: false,
  current: null,
  draft: null,
  ...fields,
})

describe('content of a form', () => {
  const blocks: FormBlock[] = [
    question('a'),
    { type: 'advice', id: 'x', when: 'after', items: ['Bez sauny.', 'Krem SPF 50.'] },
    statement,
    question('b'),
  ]

  it('is grouped by section and keeps the order inside each', () => {
    const content = contentOf(blocks)

    expect(content.questions.map(({ id }) => id)).toEqual(['a', 'b'])
    expect(content.after).toEqual({ id: 'x', text: 'Bez sauny.\nKrem SPF 50.' })
    expect(content.before.text).toBe('')
  })

  it('goes back to blocks without empty advice', () => {
    expect(blocksOf(contentOf(blocks)).map(({ id }) => id)).toEqual(['a', 'b', 'x', 'consent'])
  })

  it('ignores empty lines when looking for changes', () => {
    const content = contentOf(blocks)
    const spaced = {
      ...content,
      after: { ...content.after, text: 'Bez sauny.\n\n Krem SPF 50.\n' },
    }

    expect(sameContent(content, spaced)).toBe(true)
    expect(sameContent(content, { ...content, statements: [] })).toBe(false)
  })

  it('gives a new block an identifier the backend accepts', () => {
    expect(newId('question', contentOf(blocks))).toMatch(/^question_[a-z0-9]{1,8}$/)
  })
})

describe('moved', () => {
  it('swaps neighbours and stops at the ends', () => {
    expect(moved(['a', 'b', 'c'], 1, -1)).toEqual(['b', 'a', 'c'])
    expect(moved(['a', 'b', 'c'], 0, -1)).toEqual(['a', 'b', 'c'])
    expect(moved(['a', 'b', 'c'], 2, 1)).toEqual(['a', 'b', 'c'])
  })
})

describe('shareQuestions', () => {
  const other = template(2, { current: version([question('pregnancy', 'Czy jest Pani w ciąży?')]) })

  it('gives a new question the identifier of the same question in another form', () => {
    const own = template(1)
    const content = contentOf([question('question_1', 'Czy jest Pani w ciąży? ')])

    expect(shareQuestions(content, own, [own, other]).questions[0].id).toBe('pregnancy')
  })

  it('leaves saved questions and used identifiers alone', () => {
    const saved = question('mine', 'Czy jest Pani w ciąży?')
    const own = template(1, { draft: version([saved], null) })

    expect(shareQuestions(contentOf([saved]), own, [own, other]).questions[0].id).toBe('mine')

    const twice = contentOf([question('pregnancy', 'Inne'), question('new', saved.text)])
    const ids = shareQuestions(twice, template(3), [other]).questions.map(({ id }) => id)
    expect(ids).toEqual(['pregnancy', 'new'])
  })
})

describe('formState', () => {
  it.each([
    [{ is_example: true, draft: version([], null) }, { key: 'example' }],
    [{ draft: version([], null) }, { key: 'draft' }],
    [{ current: version([], 2) }, { key: 'inUse', number: 2 }],
    [
      { current: version([], 2), draft: version([], null) },
      { key: 'inUseWithDraft', number: 2 },
    ],
  ])('%#', (fields, state) => {
    expect(formState(template(1, fields))).toEqual(state)
  })
})

describe('services of a form', () => {
  const service = (id: number, is_archived = false) => ({ id, is_archived }) as Service
  const category = {
    services: [service(1), service(2), service(3), service(4, true)],
  } as unknown as ServiceCategory

  it('names the other form of the same kind', () => {
    const own = template(1, { services: [1] })
    const all = [
      own,
      template(2, { services: [2] }),
      template(3, { services: [3], kind: 'record' }),
      template(4, { services: [1], is_archived: true }),
    ]

    expect([...takenServices(own, all)]).toEqual([[2, 'Karta 2']])
  })

  it('ticks a whole category without taken and archived services', () => {
    const taken = new Map([[2, 'Karta 2']])
    const ticked = toggleCategory(new Set([1, 9]), category, taken)

    expect([...ticked].sort()).toEqual([1, 3, 9])
    expect([...toggleCategory(ticked, category, taken)]).toEqual([9])
  })
})

describe('consentGap', () => {
  const service = { id: 1, requires_consent: true }

  it('says what is missing for a service that requires consent', () => {
    expect(consentGap(service, [])).toBe('missing')
    expect(consentGap(service, [template(1, { services: [1], kind: 'record' })])).toBe('missing')
    expect(consentGap(service, [template(1, { services: [1] })])).toBe('notApproved')
    expect(
      consentGap(service, [template(1, { services: [1], current: version([statement]) })]),
    ).toBeUndefined()
  })

  it('leaves other services alone', () => {
    expect(consentGap({ id: 1, requires_consent: false }, [])).toBeUndefined()
    expect(consentGap({ ...service, is_archived: true }, [])).toBeUndefined()
  })
})

describe('filledParts', () => {
  const values = { salon: 'Salon A', adres_salonu: '' }

  it('fills the values in and marks what is missing', () => {
    expect(filledParts('Dane ma {salon}, {adres_salonu}.', values)).toEqual([
      { text: 'Dane ma ', missing: false },
      { text: 'Salon A', missing: false },
      { text: ', ', missing: false },
      { text: 'adres_salonu', missing: true },
      { text: '.', missing: false },
    ])
  })

  it('leaves a text without placeholders as it is', () => {
    expect(filledParts('Zgoda', values)).toEqual([{ text: 'Zgoda', missing: false }])
    expect(filledParts('', values)).toEqual([])
  })
})
