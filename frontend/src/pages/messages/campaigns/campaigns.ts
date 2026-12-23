import dayjs from 'dayjs'

import type {
  Audience,
  Campaign,
  CampaignPreview,
  CampaignPreviewInputRequest,
  CampaignRequest,
  CampaignResults,
} from '../../../api/generated/model'
import { APP_TIME_ZONE, formatDayInText } from '../../../lib/format'
import { startsAt } from '../../calendar/visitForm'
import { inQuietHours, type Settings } from '../messaging'

/** The variables of a promotion: it is about no visit. */
export const CAMPAIGN_VARIABLES = ['imie', 'salon', 'telefon_salonu', 'adres_salonu'] as const

export const LAST_VISITS = ['any', 'before', 'within'] as const

/** What the editor changes. Each way of choosing clients keeps its own choice. */
export type CampaignDraft = {
  name: string
  text: string
  mode: 'filters' | 'picked'
  audience: Required<Audience>
  picked: number[]
  excluded: number[]
  later: boolean
  /** In the salon's time; kept when "Teraz" is chosen again. */
  day: string
  time: string
}

export const EVERYONE: Required<Audience> = {
  last_visit: 'any',
  last_visit_days: 60,
  services: [],
  categories: [],
  staff_members: [],
  tags: [],
  no_upcoming_visit: true,
}

export function startDraft(campaign: Campaign, today: string): CampaignDraft {
  const sendAt = campaign.send_at ? dayjs(campaign.send_at).tz(APP_TIME_ZONE) : null
  return {
    name: campaign.name,
    text: campaign.text ?? '',
    mode: campaign.audience_mode ?? 'filters',
    audience: { ...EVERYONE, ...campaign.audience },
    picked: campaign.picked_clients ?? [],
    excluded: campaign.excluded_clients ?? [],
    later: sendAt !== null,
    day: sendAt?.format('YYYY-MM-DD') ?? dayjs(today).add(1, 'day').format('YYYY-MM-DD'),
    time: sendAt?.format('HH:mm') ?? '10:00',
  }
}

/** Empty for "Teraz", and while the day or the hour is not filled in. */
export function sendAt(draft: CampaignDraft): string | null {
  return draft.later && draft.day && draft.time ? startsAt(draft.day, draft.time) : null
}

export function draftRequest(draft: CampaignDraft): Required<CampaignRequest> {
  return {
    name: draft.name.trim(),
    text: draft.text,
    audience_mode: draft.mode,
    audience: draft.audience,
    picked_clients: draft.picked,
    excluded_clients: draft.excluded,
    send_at: sendAt(draft),
  }
}

export function previewRequest(draft: CampaignDraft): CampaignPreviewInputRequest {
  const { text, audience_mode, audience, picked_clients, excluded_clients, send_at } =
    draftRequest(draft)
  return { text, audience_mode, audience, picked_clients, excluded_clients, send_at }
}

/** A new draft; `today` gives it a name the person can change. */
export function newCampaign(name: string, picked: number[] = []): CampaignRequest {
  return {
    name,
    audience: EVERYONE,
    audience_mode: picked.length ? 'picked' : 'filters',
    picked_clients: picked,
  }
}

const NAME_LENGTH = 100

/** "Użyj jako wzoru": a draft with the same clients and text, for now and without a time. */
export function copyOf(campaign: Campaign, suffix: string): CampaignRequest {
  return {
    name: `${campaign.name.slice(0, NAME_LENGTH - suffix.length - 1)} ${suffix}`,
    text: campaign.text,
    audience_mode: campaign.audience_mode,
    audience: campaign.audience,
    picked_clients: campaign.picked_clients,
    excluded_clients: campaign.excluded_clients,
  }
}

/** How many of the clients whose SMS went booked a visit afterwards, in whole percent. */
export function bookedShare({ booked, sent }: Pick<CampaignResults, 'booked' | 'sent'>): number {
  return sent === 0 ? 0 : Math.round((booked / sent) * 100)
}

/** "23 grudnia" */
export const draftDay = (today: string) => formatDayInText(today).replace(/ \d{4}$/, '')

export type Counter = { characters: number; parts: number; longerParts: number | null }

/** The length of the SMS as it is sent; `longerParts` when a long first name needs more. */
export function smsCounter(preview: CampaignPreview): Counter {
  const { sample, longest } = preview
  return {
    characters: sample.sms.characters,
    parts: sample.sms.parts,
    longerParts: longest.sms.parts > sample.sms.parts ? longest.sms.parts : null,
  }
}

export type Blocker = 'text' | 'salonData' | 'nobody' | 'time' | 'past' | 'quiet' | 'balance'

/** Why the promotion cannot be sent yet: the first thing to fix. The backend checks it again. */
export function blocker(
  draft: CampaignDraft,
  preview: CampaignPreview,
  settings: Settings,
  balance: string | null,
  now: dayjs.Dayjs = dayjs(),
): Blocker | null {
  if (!draft.text.trim()) return 'text'
  if (preview.empty_variables.length > 0) return 'salonData'
  if (preview.receiving === 0) return 'nobody'
  const planned = sendAt(draft)
  if (draft.later && !planned) return 'time'
  if (planned && dayjs(planned).isBefore(now)) return 'past'
  const quiet = { start: settings.quiet_hours_start, end: settings.quiet_hours_end }
  if (inQuietHours(dayjs(planned ?? now).tz(APP_TIME_ZONE), quiet)) return 'quiet'
  if (balance !== null && Number(balance) < Number(preview.cost)) return 'balance'
  return null
}

export type CampaignState = 'draft' | 'planned' | 'sending' | 'sent' | 'stopped'

/** The status people see: a confirmed campaign waits, is being sent or was sent. */
export function campaignState(campaign: Campaign, now: dayjs.Dayjs = dayjs()): CampaignState {
  if (campaign.status !== 'confirmed') return campaign.status
  const results = campaign.results
  if (!results || results.waiting === 0) return 'sent'
  const started = results.waiting < results.recipients
  const due = !campaign.send_at || !dayjs(campaign.send_at).isAfter(now)
  return started || due ? 'sending' : 'planned'
}

export const STATE_COLORS: Record<CampaignState, string> = {
  draft: 'gray',
  planned: 'blue',
  sending: 'teal',
  sent: 'green',
  stopped: 'red',
}

export function toggled(ids: number[], id: number): number[] {
  return ids.includes(id) ? ids.filter((other) => other !== id) : [...ids, id]
}

/** The field with categories and services gives "c5" for a category and "s12" for a service. */
export function chosenServices(values: string[]): Pick<Audience, 'categories' | 'services'> {
  const ids = (prefix: string) =>
    values.filter((value) => value.startsWith(prefix)).map((value) => Number(value.slice(1)))
  return { categories: ids('c'), services: ids('s') }
}

export const MESSAGES_PAGE = 50
export const FIRST_MESSAGES = { page: 1, page_size: MESSAGES_PAGE }
