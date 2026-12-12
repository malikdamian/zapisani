import type {
  ClientImportCounts,
  ClientImportKindEnum,
  ClientImportRow,
} from '../../../api/generated/model'

/** The order of the preview cards; each row is counted in one of them. */
export const KINDS = [
  'new',
  'update',
  'same_phone',
  'check',
  'skipped',
] as const satisfies readonly ClientImportKindEnum[]

export type KindFilter = ClientImportKindEnum | 'all'

/** Rows shown at once; the counts cover all of them. */
export const SHOWN_ROWS = 200

/** Clients the import creates or updates: every row but the skipped ones. */
export function importableCount(counts: ClientImportCounts): number {
  return counts.new + counts.update + counts.same_phone + counts.check
}

export function rowsOfKind(rows: readonly ClientImportRow[], kind: KindFilter): ClientImportRow[] {
  return kind === 'all' ? [...rows] : rows.filter((row) => row.kind === kind)
}

type Pair = [sms: boolean, email: boolean]

/** The consent columns of a row as SMS / e-mail pairs; null without consent columns. */
export function consentPairs(
  consents: ClientImportRow['consents'],
): { notifications: Pair; marketing: Pair | null } | null {
  if (Object.keys(consents).length === 0) return null
  const value = (name: string) => consents[name] === true
  const marketing: Pair = [value('consent_sms_marketing'), value('consent_email_marketing')]
  return {
    notifications: [value('consent_sms_notifications'), value('consent_email_notifications')],
    // Marketing is shown only when she agreed to some, as most clients did not.
    marketing: marketing.some(Boolean) ? marketing : null,
  }
}

/** Fields a repeated import can change, as the API names them. */
export const CHANGED_FIELDS = [
  'first_name',
  'last_name',
  'phone',
  'email',
  'extra_contact',
  'gender',
  'address',
  'postal_code',
  'city',
  'alert',
  'notes',
  'referred_by_text',
  'legacy_last_staff_text',
  'legacy_last_staff',
  'birth_day',
  'birth_month',
  'birth_year',
  'service_discount_pct',
  'product_discount_pct',
  'legacy_last_visit_at',
  'referral_source',
  'tags',
  'consents',
] as const

export type ChangedField = (typeof CHANGED_FIELDS)[number]

export function isChangedField(field: string): field is ChangedField {
  return (CHANGED_FIELDS as readonly string[]).includes(field)
}
