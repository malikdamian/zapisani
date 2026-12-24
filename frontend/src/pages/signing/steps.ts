import type {
  ClientContent,
  FormAnswerEnum,
  GuardianRoleEnum,
  PreviousAnswer,
  QuestionBlock,
  SignRequest,
  StatementBlock,
} from '../../api/generated/model'
import { contentOf, type FormContent } from '../services/forms/forms'
import { drawingLength, type Drawing, emptyDrawing } from './signature'

/** For a client under 18 this consent is the parent's (the same rule as on the server). */
const HEALTH_CONSENT = 'health_data'

/** Shorter lines are a touch by mistake. */
const SHORTEST_SIGNATURE = 40

export type Answer = { answer: FormAnswerEnum; details: string }

/** A statement with its own tick: two forms can have statements with the same identifier. */
export type Statement = StatementBlock & { key: string }

export type FormSection = {
  version: number
  name: string
  content: FormContent
  statements: Statement[]
}

export type Previous = { signedOn: string; answers: PreviousAnswer[] }

export type Step =
  | { name: 'age' }
  | { name: 'guardian' }
  | { name: 'start' }
  | { name: 'question'; question: QuestionBlock; number: number; of: number }
  | { name: 'sign' }

/** Everything the client entered. It lives only here: never in the browser's storage. */
export type Entered = {
  adult: boolean | null
  answers: Record<string, Answer>
  ticked: string[]
  guardianName: string
  guardianRole: GuardianRoleEnum | null
  /** "Nic się nie zmieniło": only questions the previous form does not answer are asked. */
  unchanged: boolean
  usePrevious: boolean
  signature: Drawing
  guardianSignature: Drawing
}

export const nothingEntered: Entered = {
  adult: null,
  answers: {},
  ticked: [],
  guardianName: '',
  guardianRole: null,
  unchanged: false,
  usePrevious: false,
  signature: emptyDrawing,
  guardianSignature: emptyDrawing,
}

/** Null until she says it, when the client card has no full birth date. */
export function isMinor(content: ClientContent, entered: Entered): boolean | null {
  return content.minor ?? (entered.adult === null ? null : !entered.adult)
}

export function sectionsOf(content: ClientContent): FormSection[] {
  return content.forms.map((form) => {
    const blocks = contentOf(form.blocks)
    return {
      version: form.version,
      name: form.name,
      content: blocks,
      statements: blocks.statements.map((block) => ({
        ...block,
        key: `${form.version}:${block.id}`,
      })),
    }
  })
}

/** The common part, split by who ticks what and where. */
export function commonPart(content: ClientContent, minor: boolean) {
  const { texts, statements } = contentOf(content.common)
  const common = statements.map((block): Statement => ({ ...block, key: `common:${block.id}` }))
  const own = common.filter((block) => block.signer === 'client')
  return {
    texts,
    /** Before the questions: without it no health information may be entered. */
    health: minor ? [] : own.filter((block) => block.id === HEALTH_CONSENT),
    /** With the statements of the forms, at the end. */
    others: own.filter((block) => block.id !== HEALTH_CONSENT),
    guardian: minor ? common.filter((block) => block.signer === 'guardian') : [],
  }
}

/** Every question once, also when two forms ask it. */
export function questionsOf(content: ClientContent): QuestionBlock[] {
  const found = new Map<string, QuestionBlock>()
  for (const { content: form } of sectionsOf(content))
    for (const question of form.questions)
      if (!found.has(question.id)) found.set(question.id, question)
  return [...found.values()]
}

/** Her earlier answers to the questions of this form; a newer form wins. */
export function previousOf(content: ClientContent): Previous | null {
  const earlier = content.forms
    .flatMap((form) => form.previous ?? [])
    .sort((a, b) => a.signed_on.localeCompare(b.signed_on))
  if (!earlier.length) return null
  const answers = new Map(
    earlier.flatMap((form) => form.answers.map((answer) => [answer.question, answer] as const)),
  )
  return {
    signedOn: earlier[earlier.length - 1].signed_on,
    answers: questionsOf(content).flatMap((question) => answers.get(question.id) ?? []),
  }
}

export function answersFrom(previous: Previous): Record<string, Answer> {
  return Object.fromEntries(
    previous.answers.map(({ question, answer, details }) => [question, { answer, details }]),
  )
}

export function stepsOf(content: ClientContent, entered: Entered): Step[] {
  const steps: Step[] = content.minor === null ? [{ name: 'age' }] : []
  const minor = isMinor(content, entered)
  if (minor === null) return steps
  const previous = previousOf(content)
  if (minor) steps.push({ name: 'guardian' })
  // For a client under 18 the parent's step has the consent, so the start is only for a choice.
  if (!minor || previous) steps.push({ name: 'start' })
  const known = new Set(entered.unchanged ? previous?.answers.map((row) => row.question) : [])
  const questions = questionsOf(content).filter((question) => !known.has(question.id))
  questions.forEach((question, index) =>
    steps.push({ name: 'question', question, number: index + 1, of: questions.length }),
  )
  return [...steps, { name: 'sign' }]
}

export function missingStatements(statements: readonly Statement[], ticked: readonly string[]) {
  return statements.filter((block) => block.required && !ticked.includes(block.key))
}

export function isSigned(drawing: Drawing): boolean {
  return drawingLength(drawing) >= SHORTEST_SIGNATURE
}

/** The identifiers for the server. One that two forms share counts only when both are ticked. */
function tickedIds(statements: readonly Statement[], ticked: readonly string[]): string[] {
  const refused = new Set(
    statements.filter((block) => !ticked.includes(block.key)).map((block) => block.id),
  )
  return [...new Set(statements.map((block) => block.id))].filter((id) => !refused.has(id))
}

export function signRequest(
  content: ClientContent,
  entered: Entered,
  signature: string,
  guardianSignature: string,
): SignRequest {
  const minor = isMinor(content, entered) === true
  const common = commonPart(content, minor)
  const own = [
    ...common.health,
    ...common.others,
    ...sectionsOf(content).flatMap((form) => form.statements),
  ]
  return {
    adult: content.minor === null ? entered.adult : null,
    answers: questionsOf(content).flatMap(({ id }) => {
      const given = entered.answers[id]
      if (!given) return []
      const details = given.answer === 'yes' ? given.details.trim() : ''
      return [{ question: id, answer: given.answer, details }]
    }),
    ticked: tickedIds(own, entered.ticked),
    signature,
    guardian: minor
      ? {
          name: entered.guardianName.trim(),
          role: entered.guardianRole ?? '',
          ticked: tickedIds(common.guardian, entered.ticked),
          signature: guardianSignature,
        }
      : null,
    use_previous: entered.usePrevious,
  }
}
