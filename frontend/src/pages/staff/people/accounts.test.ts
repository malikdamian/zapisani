import { describe, expect, it } from 'vitest'

import type { Membership, StaffMember } from '../../../api/generated/model'
import { accountLabel, accountOptions } from './accounts'

const account = (id: number, extra: Partial<Membership> = {}): Membership => ({
  id,
  email: `user${id}@example.com`,
  first_name: '',
  last_name: '',
  role: 'staff',
  permissions: [],
  is_active: true,
  status: 'active',
  staff_member: null,
  ...extra,
})

const person = (id: number, membership: number | null = null): StaffMember => ({
  id,
  first_name: `Osoba ${id}`,
  last_name: '',
  is_active: true,
  membership,
  photo_version: '',
  position: id,
})

describe('accountLabel', () => {
  it('shows the name and the e-mail', () => {
    expect(accountLabel(account(1, { first_name: 'Anna', last_name: 'Kowalska' }))).toBe(
      'Anna Kowalska · user1@example.com',
    )
    expect(accountLabel(account(2))).toBe('user2@example.com')
  })
})

describe('accountOptions', () => {
  const accounts = [
    account(1),
    account(2),
    account(3, { is_active: false, status: 'inactive' }),
    account(4, { status: 'invited' }),
  ]
  const people = [person(10, 1), person(11)]

  it('offers accepted, active accounts nobody else has', () => {
    expect(accountOptions(accounts, people).map(({ value }) => value)).toEqual(['2'])
  })

  it('keeps the account of the person being edited, even if inactive', () => {
    expect(accountOptions(accounts, people, people[0]).map(({ value }) => value)).toEqual([
      '1',
      '2',
    ])
    const former = person(12, 3)
    expect(accountOptions(accounts, [...people, former], former).map(({ value }) => value)).toEqual(
      ['2', '3'],
    )
  })
})
