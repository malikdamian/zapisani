import type {
  CareMessage,
  CareMessageRequest,
  CareMomentEnum,
  CareSet,
} from '../../../api/generated/model'
import { emptyVariables, type Settings, type SettingsVariable } from '../messaging'

// As on the backend.
export const MAX_MESSAGES = 5
export const MAX_DAYS = 60
export const MAX_HOURS = 72
export const MOMENTS: CareMomentEnum[] = ['before', 'with_reminder', 'after']

/** A message as it is edited: a number field can be empty. */
export type DraftMessage = {
  /** Stays the same while the message is edited; new messages have no id yet. */
  key: string
  id?: number
  moment: CareMomentEnum
  days: number | ''
  hours: number | ''
  sms_text: string
  email_subject: string
  email_text: string
}

export function draftOf(message: CareMessage): DraftMessage {
  return {
    key: `saved-${message.id}`,
    id: message.id,
    moment: message.moment,
    days: message.days ?? '',
    hours: message.hours ?? '',
    sms_text: message.sms_text,
    email_subject: message.email_subject ?? '',
    email_text: message.email_text,
  }
}

export function newMessage(key: string): DraftMessage {
  return {
    key,
    moment: 'after',
    days: '',
    hours: 0,
    sms_text: '',
    email_subject: '',
    email_text: '',
  }
}

/** What is saved: only the number the moment uses, and no subject with the reminder. */
export function requestOf(draft: DraftMessage): CareMessageRequest {
  return {
    ...(draft.id !== undefined && { id: draft.id }),
    moment: draft.moment,
    days: draft.moment === 'before' ? Number(draft.days) : null,
    hours: draft.moment === 'after' ? Number(draft.hours) : null,
    sms_text: draft.sms_text,
    email_subject: draft.moment === 'with_reminder' ? '' : draft.email_subject.trim(),
    email_text: draft.email_text,
  }
}

export function sameMessages(a: readonly DraftMessage[], b: readonly DraftMessage[]): boolean {
  return JSON.stringify(a.map(requestOf)) === JSON.stringify(b.map(requestOf))
}

export type Problem = 'required' | 'days' | 'hours'
export type Problems = Partial<
  Record<'days' | 'hours' | 'sms_text' | 'email_subject' | 'email_text', Problem>
>

function isWhole(value: number | '', min: number, max: number): boolean {
  return Number.isInteger(value) && Number(value) >= min && Number(value) <= max
}

/** What has to be corrected before the message can be saved. */
export function problemsOf(draft: DraftMessage): Problems {
  const problems: Problems = {}
  if (draft.moment === 'before' && !isWhole(draft.days, 1, MAX_DAYS)) problems.days = 'days'
  if (draft.moment === 'after' && !isWhole(draft.hours, 0, MAX_HOURS)) problems.hours = 'hours'
  if (!draft.sms_text.trim()) problems.sms_text = 'required'
  if (!draft.email_text.trim()) problems.email_text = 'required'
  if (draft.moment !== 'with_reminder' && !draft.email_subject.trim()) {
    problems.email_subject = 'required'
  }
  return problems
}

/** The errors of one message from the backend's keys, e.g. ``messages.1.sms_text``. */
export function errorsOf(fields: Record<string, string>, index: number): Record<string, string> {
  const prefix = `messages.${index}.`
  return Object.fromEntries(
    Object.entries(fields)
      .filter(([key]) => key.startsWith(prefix))
      .map(([key, text]) => [key.slice(prefix.length), text]),
  )
}

/** The message to show after a save: the same one, also when it was new and got its id now. */
export function keyAfterSave(
  shown: DraftMessage | undefined,
  before: readonly DraftMessage[],
  saved: readonly DraftMessage[],
): string | undefined {
  if (!shown) return undefined
  if (shown.id !== undefined) return shown.key
  const known = new Set(before.map((message) => message.id))
  const added = saved.filter((message) => !known.has(message.id))
  const same = added.find(
    (message) => message.moment === shown.moment && message.sms_text === shown.sms_text.trim(),
  )
  return (same ?? added[0])?.key
}

export type CareState = 'example' | 'draft' | 'off' | 'noServices' | 'on'

export function careState(set: CareSet): CareState {
  if (!set.approved_at) return set.is_example ? 'example' : 'draft'
  if (!set.is_active) return 'off'
  return set.services?.length ? 'on' : 'noServices'
}

/** The services that other sets have, with the name of the set. */
export function takenByOthers(set: CareSet, all: readonly CareSet[]): Map<number, string> {
  const taken = new Map<number, string>()
  for (const other of all) {
    if (other.id === set.id) continue
    for (const service of other.services ?? []) taken.set(service, other.name)
  }
  return taken
}

/** Why the text with the reminder may not help: reminders are off or go less than 12 h before. */
export function reminderProblem(
  messages: readonly DraftMessage[],
  settings: Settings,
): 'off' | 'late' | undefined {
  if (!messages.some((message) => message.moment === 'with_reminder')) return undefined
  if (!settings.reminders_enabled) return 'off'
  return settings.reminder_timing === '2h' ? 'late' : undefined
}

export function missingSalonData(
  messages: readonly DraftMessage[],
  settings: Settings,
): SettingsVariable[] {
  const texts = messages.flatMap((m) => [m.sms_text, m.email_subject, m.email_text])
  return emptyVariables(texts.join(' '), settings)
}

/** The sent text cut into the reminder and the advice that was added to it. */
export function splitAdded(text: string, added: string): { reminder: string; rest: string } {
  const at = added ? text.lastIndexOf(added) : -1
  return at < 0
    ? { reminder: text, rest: '' }
    : { reminder: text.slice(0, at), rest: text.slice(at) }
}
