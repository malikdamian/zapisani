import dayjs, { type Dayjs } from 'dayjs'

import type {
  MessageTemplate,
  MessagingSettings,
  ReminderTimingEnum,
} from '../../api/generated/model'

/** The template variables, in the order the editor offers them. */
const VARIABLES = [
  'imie',
  'data',
  'godzina',
  'usluga',
  'pracownica',
  'salon',
  'telefon_salonu',
  'adres_salonu',
  'link_opinii',
] as const

/** Advice does not ask for a review. */
export const CARE_VARIABLES = VARIABLES.filter((name) => name !== 'link_opinii')

/** The invitation to the next visit names the service; that visit has no day or hour yet. */
const RETURN_VARIABLES = ['imie', 'usluga', 'salon', 'telefon_salonu', 'adres_salonu'] as const

/** The link to a visit works until the visit starts. */
const LINK_VARIABLES = [...VARIABLES, 'link_wizyty'] as const

export function variablesOf(kind: string): readonly string[] {
  if (kind === 'reminder' || kind === 'confirmation') return LINK_VARIABLES
  return kind === 'return_visit' ? RETURN_VARIABLES : VARIABLES
}

/** The line the backend adds to an invitation: the client must know how to resign. */
export const RESIGNATION = 'Rezygnacja: {telefon_salonu}'

/** The variables filled in from the message settings, with their fields. */
const SETTINGS_FIELDS = {
  telefon_salonu: 'salon_phone',
  adres_salonu: 'salon_address',
  link_opinii: 'review_link',
} as const
export type SettingsVariable = keyof typeof SETTINGS_FIELDS
const SETTINGS_VARIABLES = Object.keys(SETTINGS_FIELDS) as SettingsVariable[]

export function isSettingsVariable(name: string): name is SettingsVariable {
  return name in SETTINGS_FIELDS
}

/** The templates about a visit; ``freed_time`` is about a time offered to a waiting client and
 * ``return_visit`` invites a client to her next visit. */
export const VISIT_TEMPLATE_KINDS = [
  'reminder',
  'after_visit',
  'moved',
  'cancelled',
  'confirmation',
] as const
export const TEMPLATE_KINDS = [...VISIT_TEMPLATE_KINDS, 'freed_time', 'return_visit'] as const
export type TemplateKind = (typeof TEMPLATE_KINDS)[number]

export const REMINDER_TIMINGS: ReminderTimingEnum[] = ['2h', '12h', '24h', '48h', 'day_before_18']

// The day names of the messages themselves (backend messaging/rendering.py), not dayjs's.
const WEEKDAYS = ['nd', 'pon', 'wt', 'śr', 'czw', 'pt', 'sob']

/** "pon 21.12 o 10:30", as a message writes a visit's time. */
export function messageTime(moment: Dayjs): string {
  return `${WEEKDAYS[moment.day()]} ${moment.format('DD.MM')} o ${moment.format('H:mm')}`
}

/** "21:00:00" → minutes after midnight. */
function minutes(time: string): number {
  const [hours, mins] = time.split(':').map(Number)
  return hours * 60 + mins
}

function at(day: Dayjs, time: string): Dayjs {
  return day.startOf('day').add(minutes(time), 'minute')
}

export type QuietHours = { start: string; end: string }

export function inQuietHours(moment: Dayjs, quiet: QuietHours): boolean {
  const start = minutes(quiet.start)
  const end = minutes(quiet.end)
  const now = moment.hour() * 60 + moment.minute()
  if (start === end) return false
  if (start < end) return now >= start && now < end
  return now >= start || now < end
}

const EARLY_VISIT = 10 * 60

/** When a message due at ``due`` goes: the rule of the backend's outbox (``send_time``). */
export function sendTime(due: Dayjs, visit: Dayjs, quiet: QuietHours): Dayjs {
  if (!inQuietHours(due, quiet)) return due
  const end = minutes(quiet.end)
  const dueMinutes = due.hour() * 60 + due.minute()
  const morningDay = dueMinutes < end ? due.startOf('day') : due.startOf('day').add(1, 'day')
  const visitMinutes = visit.hour() * 60 + visit.minute()
  if (visit.isSame(morningDay, 'day') && visitMinutes < Math.max(EARLY_VISIT, end)) {
    return at(morningDay.subtract(1, 'day'), quiet.start).subtract(1, 'hour')
  }
  return at(morningDay, quiet.end)
}

const REMINDER_HOURS: Record<Exclude<ReminderTimingEnum, 'day_before_18'>, number> = {
  '2h': 2,
  '12h': 12,
  '24h': 24,
  '48h': 48,
}

export function reminderDue(visit: Dayjs, timing: ReminderTimingEnum): Dayjs {
  if (timing === 'day_before_18') return at(visit.subtract(1, 'day'), '18:00')
  return visit.subtract(REMINDER_HOURS[timing], 'hour')
}

export type ReminderExample = { visit: Dayjs; reminder: Dayjs; due: Dayjs; moved: boolean }

/** The worked example of Ustawienia: a Monday visit at 10:30 and when its reminder goes. */
export function reminderExample(
  timing: ReminderTimingEnum,
  quiet: QuietHours,
  today: Dayjs = dayjs(),
): ReminderExample {
  const monday = today.startOf('day').add(((8 - today.day()) % 7) + 7, 'day')
  const visit = at(monday, '10:30')
  const due = reminderDue(visit, timing)
  const reminder = sendTime(due, visit, quiet)
  return { visit, reminder, due, moved: !reminder.isSame(due) }
}

/** Puts ``{variable}`` where the cursor is, with a space before it when needed. */
export function insertVariable(
  text: string,
  variable: string,
  start: number,
  end: number = start,
): { text: string; cursor: number } {
  const before = text.slice(0, start)
  const token = `${before && !/\s$/.test(before) ? ' ' : ''}{${variable}}`
  return { text: before + token + text.slice(end), cursor: start + token.length }
}

/** A review link this long may push an SMS into a second part. */
export const LONG_REVIEW_LINK = 40

/** The API always sends every field; the generated types mark those with a default optional. */
export type Settings = Required<MessagingSettings>
export type Template = Required<MessageTemplate>

/** The salon data that a text needs and the settings do not have. */
export function emptyVariables(text: string, settings: Settings): SettingsVariable[] {
  return SETTINGS_VARIABLES.filter(
    (variable) => !settings[SETTINGS_FIELDS[variable]].trim() && text.includes(`{${variable}}`),
  )
}

export type MissingData = { variable: SettingsVariable; kinds: TemplateKind[] }

/** Whether a template is in use: the invitation has its own switch in the settings. */
export function inUse(template: Template, settings: Settings): boolean {
  return template.is_enabled && (template.kind !== 'return_visit' || settings.return_enabled)
}

function fullText({ kind, subject, text }: Template): string {
  return `${subject} ${text} ${kind === 'return_visit' ? RESIGNATION : ''}`
}

/** The empty salon data that templates in use need: messages from them do not go. */
export function missingData(templates: Template[], settings: Settings): MissingData[] {
  return SETTINGS_VARIABLES.filter((variable) => !settings[SETTINGS_FIELDS[variable]].trim())
    .map((variable) => ({
      variable,
      kinds: TEMPLATE_KINDS.filter((kind) =>
        templates.some(
          (template) =>
            template.kind === kind &&
            inUse(template, settings) &&
            fullText(template).includes(`{${variable}}`),
        ),
      ),
    }))
    .filter(({ kinds }) => kinds.length > 0)
}
