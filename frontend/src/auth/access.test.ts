import { describe, expect, it } from 'vitest'

import type { PermissionEnum } from '../api/generated/model'
import { findsClients, readsClients, seesEveryone, seesVisitDetails } from './access'

const rights = (...permissions: PermissionEnum[]) => {
  const me = { permissions }
  return [seesEveryone(me), readsClients(me), seesVisitDetails(me), findsClients(me)]
}

describe('what a person sees of visits and clients', () => {
  it('is nothing beyond their own day by default', () => {
    expect(rights()).toEqual([false, false, false, false])
    expect(rights('cash_desk', 'close_visits')).toEqual([false, false, false, false])
  })

  it('gives details and the search, but no client list, to who books her own visits', () => {
    expect(rights('manage_own_bookings', 'close_visits')).toEqual([false, false, true, true])
  })

  it('gives clients without visits to who only manages clients', () => {
    expect(rights('manage_clients')).toEqual([false, true, false, true])
  })

  it.each<PermissionEnum>(['view_all_bookings', 'manage_all_bookings'])(
    'gives everything with %s',
    (permission) => {
      expect(rights(permission)).toEqual([true, true, true, true])
    },
  )
})
