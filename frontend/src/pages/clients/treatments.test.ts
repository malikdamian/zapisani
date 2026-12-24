import { describe, expect, it } from 'vitest'

import { formBadge } from './treatments'

const form = { sealed_until: null, voided_at: null, needs_check: false, decision: 'done' as const }

describe('formBadge', () => {
  it('says nothing about a usual form', () => {
    expect(formBadge(form)).toBeUndefined()
  })

  it('puts the sealing first, then the voiding, then the answers', () => {
    const toCheck = { ...form, needs_check: true }
    const voided = { ...toCheck, voided_at: '2027-03-15T10:00:00Z' }

    expect(formBadge(toCheck)?.state).toBe('toCheck')
    expect(formBadge(voided)?.state).toBe('voided')
    expect(formBadge({ ...voided, sealed_until: '2033-03-15' })?.state).toBe('sealed')
    expect(formBadge({ ...form, decision: 'not_done' })?.state).toBe('notDone')
  })
})
