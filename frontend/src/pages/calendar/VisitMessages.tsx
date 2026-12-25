import { Alert, Button, Group, Skeleton, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import {
  getMessagingVisitsRetrieveQueryKey,
  useMessagingVisitsAfterVisitCreate,
  useMessagingVisitsRetrieve,
} from '../../api/generated/messaging/messaging'
import type { Booking } from '../../api/generated/model'
import { useCurrentUser } from '../../auth/useMe'
import { clientName } from '../clients/clients'
import { MESSAGE_COLORS, useMessageLabels } from '../messages/messageLabels'
import { MessageRow } from '../messages/MessageRow'
import { messageTime } from '../messages/messaging'
import { SendMessageModal } from '../messages/send/SendMessageModal'
import { mayMessage } from './visitActions'

/** The visit panel's "Wiadomości": what the client got about this visit and the thank-you. */
export function VisitMessages({ booking }: { booking: Booking }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const queryClient = useQueryClient()
  const [error, setError] = useState<string>()
  const [sending, setSending] = useState<'sms' | 'email' | null>(null)
  const labels = useMessageLabels()
  const messages = useMessagingVisitsRetrieve(booking.id)
  const act = useMessagingVisitsAfterVisitCreate({
    mutation: { meta: { errorHandledInline: true } },
  })
  const { refetch } = messages

  // Closing the visit, voiding its sale or moving it changes what the panel shows.
  useEffect(() => {
    void refetch()
  }, [booking.version, refetch])

  if (messages.isError) return <Alert color="red">{t('visitMessages.loadFailed')}</Alert>
  if (!messages.data) return <Skeleton h={60} />
  const { after_visit: planned } = messages.data
  // The advice has its own section above.
  const rows = messages.data.messages.filter((row) => row.kind !== 'care')
  const canAct = mayMessage(booking, me)

  const run = (send: boolean) => {
    setError(undefined)
    act.mutate(
      { bookingId: booking.id, data: { send } },
      {
        onSuccess: (data) => {
          queryClient.setQueryData(getMessagingVisitsRetrieveQueryKey(booking.id), data)
          notifications.show({
            color: 'green',
            message: t(send ? 'visitMessages.sendNowDone' : 'visitMessages.skipDone'),
          })
        },
        onError: (problem) => {
          const found = apiErrorMessages(problem)
          setError(found.message ?? Object.values(found.fields)[0] ?? t('errors.generic'))
        },
      },
    )
  }
  const actions = (send: boolean, skip: boolean) =>
    canAct &&
    (send || skip) && (
      <Group gap={6} mt={6}>
        {send && (
          <Button
            size="compact-xs"
            loading={act.isPending && act.variables?.data.send === true}
            onClick={() => run(true)}
          >
            {t('visitMessages.sendNow')}
          </Button>
        )}
        {skip && (
          <Button
            size="compact-xs"
            variant="default"
            loading={act.isPending && act.variables?.data.send === false}
            onClick={() => run(false)}
          >
            {t('visitMessages.skip')}
          </Button>
        )}
      </Group>
    )

  return (
    <Stack gap={8} pt="sm" style={{ borderTop: '1px solid var(--mantine-color-gray-3)' }}>
      <Group justify="space-between" gap="xs">
        <Text fw={600}>{t('visitMessages.title')}</Text>
        {canAct && (
          <Group gap={6}>
            <Button size="compact-sm" variant="default" onClick={() => setSending('sms')}>
              {t('sendMessage.open.sms')}
            </Button>
            <Button size="compact-sm" variant="default" onClick={() => setSending('email')}>
              {t('sendMessage.open.email')}
            </Button>
          </Group>
        )}
      </Group>
      {rows.map((row) => (
        <MessageRow
          key={row.id}
          color={MESSAGE_COLORS[row.status]}
          title={labels.title(row)}
          detail={labels.detail(row)}
        >
          {row.kind === 'after_visit' &&
            // A skipped one can still go by hand (the API says when it cannot, e.g. no consent);
            // one that is due already goes with the next run of the outbox.
            actions(
              row.status === 'skipped' ||
                (row.status === 'scheduled' && dayjs(row.due_at).isAfter(dayjs())),
              row.status === 'scheduled',
            )}
        </MessageRow>
      ))}
      {planned && (
        <MessageRow
          color={planned.problem ? 'orange' : 'blue'}
          title={t('visitMessages.thanks')}
          detail={
            planned.problem
              ? t('visitMessages.willSkip', { reason: planned.problem })
              : planned.due_at
                ? t('visitMessages.planned', { when: messageTime(dayjs(planned.due_at)) })
                : t('visitMessages.notAutomatic')
          }
        >
          {actions(!planned.problem, Boolean(planned.due_at))}
        </MessageRow>
      )}
      {rows.length === 0 && !planned && (
        <Text size="sm" c="dimmed">
          {t('visitMessages.none')}
        </Text>
      )}
      {error && <Alert color="red">{error}</Alert>}
      <SendMessageModal
        opened={sending !== null}
        onClose={() => setSending(null)}
        channel={sending ?? 'sms'}
        clientName={clientName(booking.client_info)}
        bookingId={booking.id}
      />
    </Stack>
  )
}
