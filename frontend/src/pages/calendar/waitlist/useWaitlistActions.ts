import { notifications } from '@mantine/notifications'
import { useTranslation } from 'react-i18next'

import type { ContactResultEnum, WaitlistEntry } from '../../../api/generated/model'
import {
  useWaitlistBulkCloseCreate,
  useWaitlistCloseCreate,
  useWaitlistContactsCreate,
  useWaitlistPartialUpdate,
} from '../../../api/generated/waitlist/waitlist'
import { clientName } from '../../clients/clients'
import { todayInApp } from '../../vouchers/vouchers'
import { addDays, DEFAULT_WAIT_DAYS, useRefreshWaitlist } from './waitlist'

/** The results of a call that can be noted by hand. */
export const CALL_RESULTS = [
  'no_answer',
  'thinking',
  'declined',
] as const satisfies readonly ContactResultEnum[]

export function useWaitlistActions() {
  const { t } = useTranslation()
  const refresh = useRefreshWaitlist()
  const done = (message: string) => {
    notifications.show({ color: 'green', message })
    void refresh()
  }
  // Someone may have booked or closed the entry meanwhile: show the list as it is now.
  const mutation = { onError: () => void refresh() }
  const contact = useWaitlistContactsCreate({ mutation })
  const close = useWaitlistCloseCreate({ mutation })
  const closeMany = useWaitlistBulkCloseCreate({ mutation })
  const change = useWaitlistPartialUpdate({ mutation })

  return {
    /** ``offer``: the time she was asked about, so declining it puts her last only for it. */
    note: (
      entry: WaitlistEntry,
      result: ContactResultEnum,
      offer?: { staff_member: number; starts_at: string },
    ) =>
      contact.mutate(
        { id: entry.id, data: { result, ...offer } },
        {
          onSuccess: () => done(t('waitlist.noted', { client: clientName(entry.client_info) })),
        },
      ),
    remove: (entry: WaitlistEntry) =>
      close.mutate(
        { id: entry.id },
        {
          onSuccess: () => done(t('waitlist.removed', { client: clientName(entry.client_info) })),
        },
      ),
    removeMany: (entries: readonly WaitlistEntry[], onDone: () => void) =>
      closeMany.mutate(
        { data: { ids: entries.map((entry) => entry.id) } },
        {
          onSuccess: () => {
            done(t('waitlist.removedMany', { count: entries.length }))
            onDone()
          },
        },
      ),
    prolong: (entry: WaitlistEntry) =>
      change.mutate(
        { id: entry.id, data: { date_to: addDays(todayInApp(), DEFAULT_WAIT_DAYS) } },
        {
          onSuccess: () => done(t('waitlist.prolonged', { client: clientName(entry.client_info) })),
        },
      ),
    isPending: contact.isPending || close.isPending || closeMany.isPending || change.isPending,
  }
}
