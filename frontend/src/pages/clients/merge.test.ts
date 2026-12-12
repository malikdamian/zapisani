import { describe, expect, it } from 'vitest'

import type { Client } from '../../api/generated/model'
import { defaultTake, differingGroups, groupValues } from './merge'

const client = (fields: Partial<Client>) =>
  ({
    first_name: 'Zofia',
    last_name: 'Lis',
    phone: '+48601234567',
    email: '',
    service_discount_pct: '0.00',
    product_discount_pct: '0.00',
    ...fields,
  }) as Client

describe('groupValues', () => {
  it('reads a group of fields together', () => {
    expect(groupValues(client({ birth_day: 14, birth_month: 3 }), 'birthday')).toEqual([
      14,
      3,
      undefined,
    ])
    expect(groupValues(client({ service_discount_pct: '10.00' }), 'discounts')).toEqual([10, 0])
  })
})

describe('differingGroups', () => {
  it('lists only the groups where the clients differ', () => {
    const kept = client({ alert: 'Uczulenie na lateks' })
    const other = client({ first_name: 'Zosia', email: 'zofia@example.com', alert: '' })

    expect(differingGroups(kept, other)).toEqual(['first_name', 'email', 'alert'])
  })

  it('treats a missing value and an empty one as the same', () => {
    expect(differingGroups(client({ notes: undefined }), client({ notes: '' }))).toEqual([])
  })
})

describe('defaultTake', () => {
  it('takes the other value only where the kept client has none', () => {
    const kept = client({ alert: 'Uczulenie na lateks' })
    const other = client({
      first_name: 'Zosia',
      email: 'zofia@example.com',
      alert: '',
      product_discount_pct: '5.00',
    })

    expect(defaultTake(kept, other)).toEqual(['email', 'discounts'])
  })
})
