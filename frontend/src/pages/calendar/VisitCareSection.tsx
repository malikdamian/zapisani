import { Alert, Button, Group, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import {
  getMessagingVisitsRetrieveQueryKey,
  useMessagingVisitsCareCreate,
  useMessagingVisitsRetrieve,
} from '../../api/generated/messaging/messaging'
import type {
  Booking,
  CareActionActionEnum,
  MessageStatusEnum,
  VisitCare,
} from '../../api/generated/model'
import { useCurrentUser } from '../../auth/useMe'
import { useCareTitle } from '../messages/care/useCareTitle'
import { MESSAGE_COLORS } from '../messages/messageLabels'
import { MessageRow } from '../messages/MessageRow'
import { messageTime } from '../messages/messaging'
import { careRows, offersSending, toTell } from './careRows'
import { TellClient } from './TellClient'
import { mayMessage } from './visitActions'

/** The visit panel's "Zalecenia" (docs/mockups/step11/WizytaZalecenia.dc.html). The section
 * "Wiadomości" below loads the same data and shows its loading and errors. */
export function VisitCareSection({ booking }: { booking: Booking }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const queryClient = useQueryClient()
  const title = useCareTitle()
  const [error, setError] = useState<string>()
  const messages = useMessagingVisitsRetrieve(booking.id)
  const act = useMessagingVisitsCareCreate({ mutation: { meta: { errorHandledInline: true } } })
  const care = messages.data?.care ?? []
  if (care.length === 0) return null
  const canAct = mayMessage(booking, me)
  const severalSets = new Set(care.map((entry) => entry.care_set)).size > 1

  const run = (entry: VisitCare, action: CareActionActionEnum) => {
    setError(undefined)
    act.mutate(
      { bookingId: booking.id, careMessageId: entry.care_message, data: { action } },
      {
        onSuccess: (data) => {
          queryClient.setQueryData(getMessagingVisitsRetrieveQueryKey(booking.id), data)
          notifications.show({ color: 'green', message: t(`visitCare.done.${action}`) })
        },
        onError: (problem) => {
          const found = apiErrorMessages(problem)
          setError(found.message ?? Object.values(found.fields)[0] ?? t('errors.generic'))
        },
      },
    )
  }
  const detail = (entry: VisitCare): string => {
    if (entry.state === 'went') {
      return t('visitCare.went', {
        status: t(`visitMessages.statuses.${entry.status as MessageStatusEnum}`),
        when: entry.due_at ? messageTime(dayjs(entry.due_at)) : '',
      })
    }
    if (entry.state !== 'planned') return entry.problem
    if (entry.problem) return t('visitMessages.willSkip', { reason: entry.problem })
    if (entry.due_at) return t('visitMessages.planned', { when: messageTime(dayjs(entry.due_at)) })
    return entry.hours
      ? t('visitCare.afterHours', { count: entry.hours })
      : t('visitCare.afterCheckout')
  }
  const color = (entry: VisitCare): string => {
    if (entry.state === 'went') return MESSAGE_COLORS[entry.status as MessageStatusEnum]
    if (entry.state === 'planned' && !entry.problem) return 'blue'
    return entry.state === 'skipped' ? 'gray' : 'orange'
  }
  const button = (entry: VisitCare, action: CareActionActionEnum, label: string) => (
    <Button
      size="compact-xs"
      variant={action === 'send' ? 'filled' : 'default'}
      loading={
        act.isPending &&
        act.variables?.careMessageId === entry.care_message &&
        act.variables.data.action === action
      }
      onClick={() => run(entry, action)}
    >
      {label}
    </Button>
  )

  return (
    <Stack gap={8} pt="sm" style={{ borderTop: '1px solid var(--mantine-color-gray-3)' }}>
      <Text fw={600}>{t('visitCare.title')}</Text>
      <TellClient advice={toTell(care)} />
      {careRows(care).map((entry) => (
        <MessageRow
          key={entry.care_message}
          color={color(entry)}
          title={
            severalSets
              ? t('visitCare.withSet', { title: title(entry), name: entry.care_set })
              : title(entry)
          }
          detail={detail(entry)}
        >
          {canAct && (offersSending(entry, dayjs()) || entry.can_skip || entry.can_restore) && (
            <Group gap={6} mt={6}>
              {offersSending(entry, dayjs()) && button(entry, 'send', t('visitMessages.sendNow'))}
              {entry.can_skip && button(entry, 'skip', t('visitMessages.skip'))}
              {entry.can_restore && button(entry, 'restore', t('visitCare.restore'))}
            </Group>
          )}
        </MessageRow>
      ))}
      {error && <Alert color="red">{error}</Alert>}
    </Stack>
  )
}
