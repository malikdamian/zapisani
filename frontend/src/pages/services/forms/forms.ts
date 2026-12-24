import type {
  AdviceBlock,
  FieldBlock,
  FormBlock,
  FormTemplate,
  FormVersion,
  QuestionBlock,
  ServiceCategory,
  StatementBlock,
  TextBlock,
} from '../../../api/generated/model'

/** The consents to store health information: signing needs them (ADR 013). */
export const FIXED_STATEMENTS: readonly string[] = ['health_data', 'guardian_health_data']

/** As on the backend, `treatments/blocks.py`. */
export const PLACEHOLDERS = [
  'salon',
  'adres_salonu',
  'telefon_salonu',
  'zabieg',
  'okres_przechowywania',
] as const

/**
 * The content as the editor shows it: a list per section, because the client meets the blocks
 * section by section, whatever their order in the version. Advice is text with one item per line.
 */
export type FormContent = {
  texts: TextBlock[]
  questions: QuestionBlock[]
  before: Advice
  after: Advice
  statements: StatementBlock[]
  fields: FieldBlock[]
}
type Advice = { id: string; text: string }

export type ListKey = 'texts' | 'questions' | 'statements' | 'fields'
export type ListBlock = FormContent[ListKey][number]

export function contentOf(blocks: readonly FormBlock[]): FormContent {
  const of = <T extends FormBlock>(type: T['type']) =>
    blocks.filter((block): block is T => block.type === type)
  const advice = (when: AdviceBlock['when']): Advice => {
    const found = of<AdviceBlock>('advice').filter((block) => block.when === when)
    return {
      id: found[0]?.id ?? `advice_${when}`,
      text: found.flatMap((block) => block.items).join('\n'),
    }
  }
  return {
    texts: of<TextBlock>('text'),
    questions: of<QuestionBlock>('question'),
    before: advice('before'),
    after: advice('after'),
    statements: of<StatementBlock>('statement'),
    fields: of<FieldBlock>('field'),
  }
}

export function lines(text: string): string[] {
  return text
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
}

export function blocksOf(content: FormContent): FormBlock[] {
  const advice = ({ id, text }: Advice, when: AdviceBlock['when']): AdviceBlock[] => {
    const items = lines(text)
    return items.length ? [{ type: 'advice', id, when, items }] : []
  }
  return [
    ...content.texts,
    ...content.questions,
    ...advice(content.before, 'before'),
    ...advice(content.after, 'after'),
    ...content.statements,
    ...content.fields.map((field) => ({
      ...field,
      unit: field.value === 'number' ? field.unit : null,
      choices: field.value === 'choice' ? lines(field.choices.join('\n')) : [],
    })),
  ]
}

export function sameContent(a: FormContent, b: FormContent): boolean {
  return JSON.stringify(blocksOf(a)) === JSON.stringify(blocksOf(b))
}

/** An identifier no block of the form has; it stays with the block in every later version. */
export function newId(type: FormBlock['type'], content: FormContent): string {
  const taken = new Set(blocksOf(content).map((block) => block.id))
  let id: string
  do id = `${type}_${Math.random().toString(36).slice(2, 10)}`
  while (taken.has(id))
  return id
}

export function moved<T>(items: readonly T[], index: number, by: -1 | 1): T[] {
  const target = index + by
  if (target < 0 || target >= items.length) return [...items]
  const next = [...items]
  ;[next[index], next[target]] = [next[target], next[index]]
  return next
}

/**
 * A new question with the words of a question in another form gets its identifier, so a client
 * with both treatments answers it once. Questions already saved in this form keep theirs.
 */
export function shareQuestions(
  content: FormContent,
  template: FormTemplate,
  all: readonly FormTemplate[],
): FormContent {
  const blocks = (item: FormTemplate) => [
    ...(item.current?.blocks ?? []),
    ...(item.draft?.blocks ?? []),
  ]
  const saved = new Set(blocks(template).map((block) => block.id))
  const known = new Map<string, string>()
  for (const other of all) {
    if (other.id === template.id || other.is_archived) continue
    for (const block of blocks(other)) {
      if (block.type === 'question') known.set(block.text.trim(), block.id)
    }
  }
  const used = new Set(blocksOf(content).map((block) => block.id))
  return {
    ...content,
    questions: content.questions.map((question) => {
      const id = known.get(question.text.trim())
      if (!id || saved.has(question.id) || used.has(id)) return question
      used.add(id)
      return { ...question, id }
    }),
  }
}

export type FormState =
  { key: 'example' | 'draft' } | { key: 'inUse' | 'inUseWithDraft'; number: number }

export function formState(template: Pick<FormTemplate, 'is_example' | 'current' | 'draft'>) {
  const number = template.current?.number
  const state: FormState = number
    ? { key: template.draft ? 'inUseWithDraft' : 'inUse', number }
    : { key: template.is_example ? 'example' : 'draft' }
  return state
}

/** What the editor shows: the draft, or the version in use. */
export function shownVersion(
  template: Pick<FormTemplate, 'current' | 'draft'>,
): FormVersion | null {
  return template.draft ?? template.current
}

/** For each service, the name of another active form of the same kind it already has. */
export function takenServices(
  template: FormTemplate,
  all: readonly FormTemplate[],
): Map<number, string> {
  const taken = new Map<number, string>()
  for (const other of all) {
    if (other.id === template.id || other.kind !== template.kind || other.is_archived) continue
    for (const service of other.services ?? []) taken.set(service, other.name)
  }
  return taken
}

/** Ticks every free service of the category, or clears them when all are ticked. */
export function toggleCategory(
  selected: ReadonlySet<number>,
  category: ServiceCategory,
  taken: ReadonlyMap<number, string>,
): Set<number> {
  const free = category.services
    .filter((service) => !service.is_archived && !taken.has(service.id))
    .map((service) => service.id)
  const next = new Set(selected)
  const all = free.every((id) => next.has(id))
  for (const id of free) {
    if (all) next.delete(id)
    else next.add(id)
  }
  return next
}

export type ConsentGap = 'missing' | 'notApproved'

/** Why the client of a service that requires consent has nothing to sign yet. */
export function consentGap(
  service: { id: number; requires_consent?: boolean; is_archived?: boolean },
  templates: readonly FormTemplate[],
): ConsentGap | undefined {
  if (!service.requires_consent || service.is_archived) return undefined
  const template = templates.find(
    (item) =>
      item.kind === 'consent' && !item.is_archived && (item.services ?? []).includes(service.id),
  )
  if (!template) return 'missing'
  return template.current ? undefined : 'notApproved'
}

/** The text with its placeholders filled in, cut where one is ``missing``: unknown or empty. */
export function filledParts(
  text: string,
  values: Partial<Record<string, string>>,
): { text: string; missing: boolean }[] {
  // A pattern with a group keeps the placeholders in the result, at every second place.
  return text
    .split(/\{([^{}]*)\}/)
    .map((part, index) =>
      index % 2 === 0
        ? { text: part, missing: false }
        : { text: values[part] || part, missing: !values[part] },
    )
    .filter((part) => part.text)
}
