import { describe, expect, it } from 'vitest'

import '../../lib/format'
import type { Booking, Client, ClientTag } from '../../api/generated/model'
import {
  apiParams,
  birthdayLabel,
  changedConsents,
  clientName,
  consentValues,
  exportParams,
  neverAskedForPromotions,
  filtersToSearchParams,
  monthOptions,
  parseFilters,
  resolveTags,
  isTypedName,
  isUnpaid,
  splitVisits,
} from './clients'

const client = (fields: Partial<Client> = {}) => ({ first_name: 'Zofia', ...fields }) as Client
const tag = (id: number, name: string) => ({ id, name, color: '#E9ECEF', is_archived: false })

describe('filters', () => {
  it('round-trips through the address', () => {
    const filters = {
      search: 'lucja',
      tags: [3, 5],
      withAlert: true,
      noSmsMarketing: false,
      archived: true,
      page: 2,
      order: '-last_visit_at' as const,
    }

    expect(parseFilters(filtersToSearchParams(filters))).toEqual(filters)
    expect(filtersToSearchParams(filters).toString()).toBe(
      'search=lucja&tag=3&tag=5&alert=1&archived=1&page=2&order=-last_visit_at',
    )
  })

  it('starts on the first page of active clients', () => {
    expect(parseFilters(new URLSearchParams('page=x&tag=a'))).toEqual({
      search: '',
      tags: [],
      withAlert: false,
      noSmsMarketing: false,
      archived: false,
      page: 1,
      order: 'name',
    })
  })

  it('sorts by name unless a known order is asked for', () => {
    expect(parseFilters(new URLSearchParams('order=phone')).order).toBe('name')
    expect(apiParams(parseFilters(new URLSearchParams('order=-name'))).ordering).toEqual([
      '-last_name',
      '-first_name',
    ])
    expect(apiParams(parseFilters(new URLSearchParams('order=last_visit_at'))).ordering).toEqual([
      'last_visit_at',
    ])
  })

  it('asks the API only for the filters in use', () => {
    const filters = parseFilters(new URLSearchParams('search=%20'))

    expect(apiParams(filters)).toEqual({
      search: undefined,
      tag: undefined,
      has_alert: undefined,
      is_archived: false,
      page: 1,
      page_size: 50,
    })
  })
})

describe('clientName', () => {
  it('joins the names that are set', () => {
    expect(clientName(client({ last_name: 'Lis' }))).toBe('Zofia Lis')
    expect(clientName(client({ last_name: '' }))).toBe('Zofia')
  })
})

describe('consents', () => {
  const before = consentValues(
    client({
      consents: [
        {
          channel: 'sms',
          purpose: 'notifications',
          granted: true,
          recorded_at: null,
          recorded_by: null,
        },
        {
          channel: 'sms',
          purpose: 'marketing',
          granted: false,
          recorded_at: null,
          recorded_by: null,
        },
      ],
    }),
  )

  it('reads the current answers, no where nothing is known', () => {
    expect(before).toEqual({
      sms_notifications: true,
      sms_marketing: false,
      email_notifications: false,
      email_marketing: false,
    })
    expect(consentValues(undefined).sms_notifications).toBe(false)
  })

  it('sends only the changed answers', () => {
    const after = { ...before, sms_notifications: false, email_marketing: true }

    expect(changedConsents(before, after)).toEqual([
      { channel: 'sms', purpose: 'notifications', granted: false },
      { channel: 'email', purpose: 'marketing', granted: true },
    ])
    expect(changedConsents(before, before)).toEqual([])
  })
})

describe('resolveTags', () => {
  const tags: ClientTag[] = [tag(1, 'Stała klientka'), tag(2, 'VIP')]

  it('finds known tags by name and lists the new ones once', () => {
    expect(resolveTags(['vip', 'Laser', ' laser ', 'STAŁA KLIENTKA', 'VIP', ''], tags)).toEqual({
      ids: [2, 1],
      missing: ['Laser'],
    })
  })
})

describe('birthday', () => {
  it('shows the day and month, and the year when known', () => {
    expect(birthdayLabel(client({ birth_day: 14, birth_month: 3 }))).toBe('14 marca')
    expect(birthdayLabel(client({ birth_day: 29, birth_month: 2, birth_year: 1996 }))).toBe(
      '29 lutego 1996',
    )
    expect(birthdayLabel(client({ birth_day: 14 }))).toBe('')
  })

  it('names the months', () => {
    expect(monthOptions()[0]).toEqual({ value: '1', label: 'styczeń' })
    expect(monthOptions()).toHaveLength(12)
  })
})

describe('neverAskedForPromotions', () => {
  const answer = (granted: boolean, recorded_at: string | null) =>
    client({
      consents: [
        { channel: 'sms', purpose: 'marketing', granted, recorded_at, recorded_by: null },
        {
          channel: 'sms',
          purpose: 'notifications',
          granted: true,
          recorded_at: '2026-12-01T10:00:00Z',
          recorded_by: null,
        },
      ],
    })

  it('is true only until the client answers, also with a no', () => {
    expect(neverAskedForPromotions(answer(false, null))).toBe(true)
    expect(neverAskedForPromotions(answer(false, '2026-12-01T10:00:00Z'))).toBe(false)
    expect(neverAskedForPromotions(answer(true, '2026-12-01T10:00:00Z'))).toBe(false)
  })
})

describe('exportParams', () => {
  it('exports only the clients without the consent when the list shows them', () => {
    const filters = parseFilters(new URLSearchParams('noSmsMarketing=1'))

    expect(filtersToSearchParams(filters).toString()).toBe('noSmsMarketing=1')
    expect(apiParams(filters).sms_marketing).toBe(false)
    expect(exportParams(filters).sms_marketing).toBe(false)
  })

  it('exports what the list shows, on every page', () => {
    const filters = parseFilters(new URLSearchParams('search=lis&tag=2&page=3'))

    expect(exportParams(filters)).toEqual({
      search: 'lis',
      tag: [2],
      has_alert: undefined,
      is_archived: false,
    })
  })
})

describe('splitVisits', () => {
  const visit = (id: number, status: string, start: string) =>
    ({ id, status, items: [{ starts_at: start }] }) as unknown as Booking
  const now = new Date('2026-12-12T12:00:00+01:00')

  it('puts open visits ahead first, soonest first, and the rest newest first', () => {
    const { upcoming, history } = splitVisits(
      [
        visit(1, 'scheduled', '2027-01-10T10:00:00+01:00'),
        visit(2, 'confirmed', '2026-12-20T10:00:00+01:00'),
        visit(3, 'cancelled_client', '2026-12-22T10:00:00+01:00'),
        visit(4, 'completed', '2026-11-02T10:00:00+01:00'),
        visit(5, 'scheduled', '2026-12-01T10:00:00+01:00'),
      ],
      now,
    )

    expect(upcoming.map((booking) => booking.id)).toEqual([2, 1])
    expect(history.map((booking) => booking.id)).toEqual([3, 5, 4])
  })

  it('names a past visit that was never closed', () => {
    const past = '2026-12-01T10:00:00+01:00'

    expect(isUnpaid(visit(1, 'confirmed', past), now)).toBe(true)
    expect(isUnpaid(visit(2, 'scheduled', '2027-01-10T10:00:00+01:00'), now)).toBe(false)
    expect(isUnpaid(visit(3, 'completed', past), now)).toBe(false)
    expect(isUnpaid(visit(4, 'no_show', past), now)).toBe(false)
  })
})

describe('isTypedName', () => {
  const client = { first_name: 'Łucja', last_name: 'Śliwińska Nowak' }

  it('needs the last name, in any case and without Polish characters too', () => {
    expect(isTypedName(client, 'Śliwińska Nowak')).toBe(true)
    expect(isTypedName(client, '  sliwinska  NOWAK ')).toBe(true)
    expect(isTypedName(client, 'Śliwińska')).toBe(false)
    expect(isTypedName(client, 'Łucja')).toBe(false)
    expect(isTypedName(client, ' ')).toBe(false)
  })

  it('takes the first name of a client without a last one', () => {
    expect(isTypedName({ first_name: 'Łucja', last_name: '' }, 'lucja')).toBe(true)
    expect(isTypedName({ first_name: 'Łucja', last_name: '' }, '')).toBe(false)
  })
})
