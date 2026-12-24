import dayjs from 'dayjs'

import type {
  Booking,
  FormAnswerEnum,
  FormBlock,
  HandedOver,
  PermissionEnum,
  QuestionBlock,
  SignedForm,
  StatementBlock,
  VisitForms,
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

/** A phone or a tablet: the device in the hand is then the first choice. */
export const TOUCH = '(pointer: coarse)'

/** What happened to the shown code. The visit has one waiting form at a time, so another time of its
 * end means another code or "Na tym urządzeniu". */
export function codeState(
  code: HandedOver | null,
  { waiting, needed }: Pick<VisitForms, 'waiting' | 'needed'>,
): 'none' | 'shown' | 'opened' | 'signed' | 'ended' {
  if (!code) return 'none'
  // The two answers of the server write the same moment with a different precision.
  const time = (value: string) => new Date(value).getTime()
  if (waiting && time(waiting.expires_at) === time(code.expires_at))
    return waiting.opened_at ? 'opened' : 'shown'
  return needed.length === 0 ? 'signed' : 'ended'
}

/** What unlocks this device after the client signs, and whether to offer the way to set a PIN. */
export function unlockHint(
  { has_signing_pin: hasPin }: Pick<VisitForms, 'has_signing_pin'>,
  permissions: readonly PermissionEnum[],
): { by: 'pin' | 'password'; mayChange: boolean } {
  return {
    by: hasPin ? 'pin' : 'password',
    mayChange: !hasPin && permissions.includes('manage_settings'),
  }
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
