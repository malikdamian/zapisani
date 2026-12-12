import { describe, expect, it } from 'vitest'

import type { ClientImportRow } from '../../../api/generated/model'
import { consentPairs, importableCount, rowsOfKind } from './importRows'

const row = (number: number, kind: ClientImportRow['kind']) => ({ number, kind }) as ClientImportRow

describe('importableCount', () => {
  it('counts every row but the skipped ones', () => {
    expect(importableCount({ new: 10, update: 2, same_phone: 1, check: 3, skipped: 5 })).toBe(16)
  })
})

describe('rowsOfKind', () => {
  const rows = [row(2, 'new'), row(3, 'skipped'), row(4, 'new')]

  it('filters by the chosen card', () => {
    expect(rowsOfKind(rows, 'new').map((item) => item.number)).toEqual([2, 4])
    expect(rowsOfKind(rows, 'all')).toHaveLength(3)
  })
})

describe('consentPairs', () => {
  it('reads SMS and e-mail answers, marketing only when given', () => {
    expect(
      consentPairs({
        consent_sms_notifications: true,
        consent_sms_marketing: false,
        consent_email_notifications: false,
        consent_email_marketing: false,
      }),
    ).toEqual({ notifications: [true, false], marketing: null })
    expect(
      consentPairs({ consent_sms_notifications: true, consent_email_marketing: true }),
    ).toEqual({ notifications: [true, false], marketing: [false, true] })
  })

  it('is empty without consent columns', () => {
    expect(consentPairs({})).toBeNull()
  })
})
