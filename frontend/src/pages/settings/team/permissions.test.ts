import { describe, expect, it } from 'vitest'

import type { Me, Membership } from '../../../api/generated/model'
import { PermissionEnum } from '../../../api/generated/model'
import { canChangePermissions, memberActions, PERMISSION_GROUPS } from './permissions'

describe('PERMISSION_GROUPS', () => {
  it('lists every permission once', () => {
    const grouped = PERMISSION_GROUPS.flatMap((group) => group.permissions)

    expect([...grouped].sort()).toEqual(Object.values(PermissionEnum).sort())
  })
})

describe('canChangePermissions', () => {
  const actor: PermissionEnum[] = ['edit_own_schedule', 'manage_staff', 'manage_services']

  it('allows giving and taking away permissions the actor has', () => {
    expect(canChangePermissions(['edit_own_schedule'], ['manage_services'], actor)).toBe(true)
  })

  it('refuses giving a permission the actor does not have', () => {
    expect(canChangePermissions([], ['view_finance'], actor)).toBe(false)
  })

  it('refuses taking away a permission the actor does not have', () => {
    expect(canChangePermissions(['view_finance'], [], actor)).toBe(false)
  })

  it('ignores permissions that stay the same', () => {
    expect(canChangePermissions(['view_finance'], ['view_finance'], actor)).toBe(true)
  })
})

describe('memberActions', () => {
  const me = { email: 'me@example.com' } as Me
  const member = (changes: Partial<Membership>): Membership => ({
    id: 1,
    email: 'ewa@example.com',
    first_name: 'Ewa',
    last_name: 'Nowak',
    role: 'staff',
    permissions: ['edit_own_schedule'],
    is_active: true,
    status: 'active',
    staff_member: null,
    ...changes,
  })

  it('offers only the history for the owner and for yourself', () => {
    expect(memberActions(member({ role: 'owner' }), me)).toEqual(['history'])
    expect(memberActions(member({ email: me.email }), me)).toEqual(['history'])
  })

  it('offers sending the invitation again only for pending invitations', () => {
    expect(memberActions(member({ status: 'invited' }), me)).toEqual([
      'edit',
      'resendInvitation',
      'deactivate',
      'history',
    ])
    expect(memberActions(member({}), me)).toEqual(['edit', 'deactivate', 'history'])
  })

  it('opens the staff profile of a linked account first', () => {
    expect(memberActions(member({ staff_member: 7 }), me)).toEqual([
      'staffProfile',
      'edit',
      'deactivate',
      'history',
    ])
    expect(memberActions(member({ role: 'owner', staff_member: 7 }), me)).toEqual([
      'staffProfile',
      'history',
    ])
  })

  it('offers activation for an inactive person', () => {
    expect(memberActions(member({ is_active: false, status: 'inactive' }), me)).toEqual([
      'edit',
      'activate',
      'history',
    ])
  })
})
