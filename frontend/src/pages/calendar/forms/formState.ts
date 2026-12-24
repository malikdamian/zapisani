import dayjs from 'dayjs'

import type {
  Booking,
  FormAnswerEnum,
  FormBlock,
  QuestionBlock,
  SignedForm,
  StatementBlock,
  VisitFormStateEnum,
} from '../../../api/generated/model'
import { APP_TIME_ZONE } from '../../../lib/format'
import { isActive } from '../calendar'
import { visitStart } from '../visitActions'

export const STATE_COLORS: Record<VisitFormStateEnum, string> = {
  missing: 'orange',
  waiting: 'blue',
  needs_guardian: 'orange',
  to_check: 'red',
  not_done: 'red',
  signed: 'green',
}

/** A form is signed on the day of the visit only. */
export function isSigningDay(booking: Booking, now: Date = new Date()): boolean {
  const start = visitStart(booking)
  const day = (date: Date) => dayjs(date).tz(APP_TIME_ZONE).format('YYYY-MM-DD')
  return start !== null && isActive(booking.status) && day(start) === day(now)
}

export type GivenAnswer = {
  id: string
  question: string
  answer: FormAnswerEnum
  details: string
  flagged: boolean
}

const isQuestion = (block: FormBlock): block is QuestionBlock => block.type === 'question'
const isStatement = (block: FormBlock): block is StatementBlock => block.type === 'statement'

/** The client's answers in the order of the form. */
export function givenAnswers({ content, flags }: Pick<SignedForm, 'content' | 'flags'>) {
  return [...content.common, ...content.blocks].filter(isQuestion).flatMap((block) => {
    const given = content.answers[block.id]
    if (!given) return []
    const { answer, details } = given
    const flagged = flags.includes(block.id)
    return [{ id: block.id, question: block.text, answer, details, flagged } as GivenAnswer]
  })
}

export function tickedStatements({ content }: Pick<SignedForm, 'content'>): StatementBlock[] {
  return [...content.common, ...content.blocks]
    .filter(isStatement)
    .filter((block) => content.ticked.includes(block.id))
}
