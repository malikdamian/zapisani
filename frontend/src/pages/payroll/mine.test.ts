import { describe, expect, it } from 'vitest'

import type { MyService } from '../../api/generated/model'
import { serviceNotes } from './mine'

const item = (fields: Partial<MyService>) =>
  ({
    list_price: '140.00',
    discount: '0.00',
    price: '140.00',
    is_free: false,
    with_voucher: false,
    ...fields,
  }) as MyService

describe('serviceNotes', () => {
  it('marks a discount, a voucher and a free service', () => {
    expect(serviceNotes(item({ discount: '14.00', price: '126.00' }))).toEqual([
      { kind: 'discount', percent: 10 },
    ])
    expect(serviceNotes(item({ with_voucher: true }))).toEqual([{ kind: 'voucher' }])
    expect(serviceNotes(item({ is_free: true, discount: '140.00', price: '0.00' }))).toEqual([
      { kind: 'free' },
    ])
    expect(serviceNotes(item({}))).toEqual([])
  })
})
