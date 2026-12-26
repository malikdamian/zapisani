import type { OnlineBookingSettings, OnlineMissingEnum } from '../../../api/generated/model'
import { messagesTabs } from '../../messages/tabs'
import { servicesTabs } from '../../services/tabs'
import { staffTabs } from '../../staff/tabs'

/** The fields saved together with "Zapisz"; the switch and the logo are saved at once. */
const DRAFT_FIELDS = [
  'min_notice_hours',
  'max_days_ahead',
  'cancel_limit_hours',
  'max_open_visits',
  'same_service_days',
  'daily_sms_codes',
  'color',
  'welcome_text',
  'privacy_notice',
  'terms',
] as const
export type Draft = Required<Pick<OnlineBookingSettings, (typeof DRAFT_FIELDS)[number]>>

export function draftOf(saved: OnlineBookingSettings): Draft {
  return Object.fromEntries(DRAFT_FIELDS.map((field) => [field, saved[field]])) as Draft
}

export function changedFields(saved: OnlineBookingSettings, draft: Draft): Partial<Draft> {
  return Object.fromEntries(
    DRAFT_FIELDS.filter((field) => saved[field] !== draft[field]).map((field) => [
      field,
      draft[field],
    ]),
  )
}

/** The limits with the range the API takes. */
export const LIMITS = [
  { field: 'min_notice_hours', min: 0, max: 168, unit: 'hours' },
  { field: 'max_days_ahead', min: 1, max: 365, unit: 'days' },
  { field: 'cancel_limit_hours', min: 0, max: 168, unit: 'hours' },
  { field: 'max_open_visits', min: 1, max: 20, unit: null },
  { field: 'same_service_days', min: 0, max: 90, unit: 'days' },
  { field: 'daily_sms_codes', min: 1, max: 1000, unit: null },
] as const

/** Where to fill in what is missing: an id on this page, or another page. */
export const MISSING_LINKS: Record<OnlineMissingEnum, string> = {
  terms: '#online-terms',
  privacy_notice: '#online-privacy-notice',
  services: servicesTabs.priceList.path,
  people: staffTabs.people.path,
  people_services: staffTabs.people.path,
  confirmation: messagesTabs.settings.path,
}

export const LOGO_TYPES = ['image/jpeg', 'image/png', 'image/webp']
export const MAX_LOGO_SIZE = 2 * 1024 * 1024

/** A quick check before upload; the server checks the content itself. */
export function logoProblem(file: Pick<File, 'size' | 'type'>): 'tooBig' | 'wrongType' | null {
  if (file.size > MAX_LOGO_SIZE) return 'tooBig'
  if (file.type && !LOGO_TYPES.includes(file.type)) return 'wrongType'
  return null
}
