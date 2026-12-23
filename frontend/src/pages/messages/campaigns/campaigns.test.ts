import dayjs from 'dayjs'
import { describe, expect, it } from 'vitest'

import type { Campaign, CampaignPreview, CampaignResults } from '../../../api/generated/model'
import type { Settings } from '../messaging'
import {
  blocker,
  bookedShare,
  campaignState,
  chosenServices,
  copyOf,
  draftDay,
  draftRequest,
  EVERYONE,
  newCampaign,
  previewRequest,
  sendAt,
  smsCounter,
  startDraft,
  toggled,
} from './campaigns'

const TODAY = '2026-12-23'
const NOON = dayjs('2026-12-23T11:00:00Z')

function campaign(changes: Partial<Campaign> = {}): Campaign {
  return {
    id: 1,
    name: 'Laser',
    text: 'Cześć {imie}!',
    status: 'draft',
    send_at: null,
    results: null,
    ...changes,
  } as Campaign
}

function sms(parts: number, characters = 100): CampaignPreview['sample'] {
  return {
    first_name: 'Anna',
    text: '',
    sms: { characters, parts, cost: '0.16', unicode_characters: [] },
  } as unknown as CampaignPreview['sample']
}

function preview(changes: Partial<CampaignPreview> = {}): CampaignPreview {
  return {
    matching: 148,
    receiving: 61,
    left_out: [],
    recent_campaign: 0,
    parts: 61,
    cost: '9.76',
    sample: sms(1),
    longest: sms(1),
    empty_variables: [],
    ...changes,
  }
}

const settings = { quiet_hours_start: '21:00:00', quiet_hours_end: '08:00:00' } as Settings

describe('startDraft and draftRequest', () => {
  it('shows the planned time in the salon time zone and sends the same moment', () => {
    const draft = startDraft(campaign({ send_at: '2027-01-04T09:00:00Z' }), TODAY)

    expect([draft.later, draft.day, draft.time]).toEqual([true, '2027-01-04', '10:00'])
    expect(draftRequest(draft).send_at).toBe('2027-01-04T09:00:00.000Z')
  })

  it('offers tomorrow at 10:00 but sends now until that is chosen', () => {
    const draft = startDraft(campaign(), TODAY)

    expect([draft.later, draft.day, draft.time]).toEqual([false, '2026-12-24', '10:00'])
    expect(sendAt(draft)).toBeNull()
    expect(sendAt({ ...draft, later: true })).toBe('2026-12-24T09:00:00.000Z')
    expect(sendAt({ ...draft, later: true, time: '' })).toBeNull()
  })

  it('keeps the choices of both ways of choosing clients', () => {
    const draft = {
      ...startDraft(campaign({ audience: { ...EVERYONE, tags: [3] } }), TODAY),
      mode: 'picked' as const,
      picked: [7],
    }

    const request = previewRequest(draft)
    expect(request.audience_mode).toBe('picked')
    expect(request.picked_clients).toEqual([7])
    expect(request.audience?.tags).toEqual([3])
  })
})

describe('newCampaign', () => {
  it('is for the ticked clients when there are some', () => {
    expect(newCampaign('A').audience_mode).toBe('filters')
    expect(newCampaign('A', [4, 5])).toMatchObject({
      audience_mode: 'picked',
      picked_clients: [4, 5],
    })
    expect(draftDay(TODAY)).toBe('23 grudnia')
  })
})

describe('smsCounter', () => {
  it('counts the SMS as it is sent', () => {
    expect(smsCounter(preview({ sample: sms(2, 201), longest: sms(2) }))).toEqual({
      characters: 201,
      parts: 2,
      longerParts: null,
    })
  })

  it('warns when a longer first name needs another part', () => {
    expect(smsCounter(preview({ longest: sms(2) })).longerParts).toBe(2)
  })
})

describe('blocker', () => {
  const draft = startDraft(campaign(), TODAY)
  const later = { ...draft, later: true }

  it('lets a finished promotion go', () => {
    expect(blocker(draft, preview(), settings, null, NOON)).toBeNull()
    expect(blocker(later, preview(), settings, '9.76', NOON)).toBeNull()
  })

  it.each([
    ['text', { ...draft, text: ' ' }, preview()],
    ['salonData', draft, preview({ empty_variables: ['telefon_salonu'] })],
    ['nobody', draft, preview({ receiving: 0 })],
    ['time', { ...later, time: '' }, preview()],
    ['past', { ...later, day: TODAY, time: '11:59' }, preview()],
    ['quiet', { ...later, time: '21:00' }, preview()],
    ['quiet', { ...later, time: '07:59' }, preview()],
  ])('names what to fix: %s', (reason, changed, numbers) => {
    expect(blocker(changed, numbers, settings, null, NOON)).toBe(reason)
  })

  it('does not send now in the quiet hours', () => {
    const night = dayjs('2026-12-23T22:30:00Z')
    expect(blocker(draft, preview(), settings, null, night)).toBe('quiet')
  })

  it('needs the balance to cover the price, when SMSAPI gave it', () => {
    expect(blocker(draft, preview(), settings, '9.75', NOON)).toBe('balance')
  })
})

describe('campaignState', () => {
  const results = (waiting: number, recipients = 10) =>
    ({ waiting, recipients }) as unknown as CampaignResults
  const confirmed = (changes: Partial<Campaign>) =>
    campaignState(campaign({ status: 'confirmed', ...changes }), NOON)

  it('works out what a confirmed campaign is doing', () => {
    expect(confirmed({ send_at: '2027-01-04T09:00:00Z', results: results(10) })).toBe('planned')
    expect(confirmed({ send_at: '2026-12-23T10:00:00Z', results: results(10) })).toBe('sending')
    expect(confirmed({ results: results(10) })).toBe('sending')
    expect(confirmed({ results: results(4) })).toBe('sending')
    expect(confirmed({ results: results(0) })).toBe('sent')
  })

  it('keeps the other statuses', () => {
    expect(campaignState(campaign())).toBe('draft')
    expect(campaignState(campaign({ status: 'stopped', results: results(0) }))).toBe('stopped')
  })
})

describe('toggled', () => {
  it('adds and removes', () => {
    expect(toggled([1], 2)).toEqual([1, 2])
    expect(toggled([1, 2], 1)).toEqual([2])
  })
})

describe('chosenServices', () => {
  it('splits categories from services', () => {
    expect(chosenServices(['c5', 's12', 'c1'])).toEqual({ categories: [5, 1], services: [12] })
  })
})

describe('copyOf', () => {
  it('takes the clients and the text, but not the time', () => {
    const sent = campaign({
      status: 'confirmed',
      audience_mode: 'picked',
      picked_clients: [7],
      send_at: '2026-11-23T10:00:00Z',
    })

    const copy = copyOf(sent, '(kopia)')

    expect(copy).toMatchObject({
      name: 'Laser (kopia)',
      text: 'Cześć {imie}!',
      audience_mode: 'picked',
      picked_clients: [7],
    })
    expect(copy.send_at).toBeUndefined()
  })

  it('keeps the name within the limit', () => {
    expect(copyOf(campaign({ name: 'a'.repeat(100) }), '(kopia)').name).toHaveLength(100)
  })
})

describe('bookedShare', () => {
  it('is a part of the clients whose SMS went', () => {
    expect(bookedShare({ booked: 19, sent: 142 })).toBe(13)
    expect(bookedShare({ booked: 0, sent: 0 })).toBe(0)
  })
})
