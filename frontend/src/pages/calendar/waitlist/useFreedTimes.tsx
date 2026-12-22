import { Button, Group, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { Booking } from '../../../api/generated/model'
import { countWaiting, type FreedTime, freedTimes } from './freed'

const NOTICE_MS = 10_000

/** The time a visit left when it moved. The server does not store it, so the calendar remembers
 * the last move for the visit's panel. */
export function useFreedTimes(onShow: (booking: Booking) => void) {
  const { t } = useTranslation()
  const [freed, setFreed] = useState<{ visit: number; times: FreedTime[] } | null>(null)

  /** Remembers the old time and answers with how many clients wait for it. */
  const moved = async (before: Booking, after: Booking): Promise<number> => {
    const times = freedTimes(before, after)
    setFreed({ visit: after.id, times })
    return countWaiting(times)
  }
  /** After an edit, whose own message has no room for "Pokaż". */
  const notify = async (before: Booking, after: Booking) => {
    const count = await moved(before, after)
    if (count === 0) return
    const id = `freed-${after.id}-${after.version}`
    notifications.show({
      id,
      autoClose: NOTICE_MS,
      message: (
        <Group justify="space-between" wrap="nowrap" gap="sm">
          <Text size="sm">{t('waitlist.freed.waiting', { count })}</Text>
          <Button
            size="compact-sm"
            style={{ flex: 'none' }}
            variant="subtle"
            onClick={() => {
              notifications.hide(id)
              onShow(after)
            }}
          >
            {t('waitlist.freed.show')}
          </Button>
        </Group>
      ),
    })
  }

  return {
    of: (booking: Booking) => (freed?.visit === booking.id ? freed.times : []),
    moved,
    notify,
    forget: () => setFreed(null),
    onShow,
  }
}
