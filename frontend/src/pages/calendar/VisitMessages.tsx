import { Alert, Badge, Button, Group, Paper, Skeleton, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { type ReactNode, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import {
  getMessagingVisitsRetrieveQueryKey,
  useMessagingVisitsAfterVisitCreate,
  useMessagingVisitsRetrieve,
} from '../../api/generated/messaging/messaging'
import type { Booking, VisitMessage, VisitMessageStatusEnum } from '../../api/generated/model'
import { useCurrentUser } from '../../auth/useMe'
import { messageTime } from '../messages/messaging'
import { mayMessage } from './visitActions'

const STATUS_COLORS: Record<VisitMessageStatusEnum, string> = {
  scheduled: 'blue',
  sending: 'blue',
  sent: 'teal',
  delivered: 'green',
  failed: 'red',
  skipped: 'orange',
  cancelled: 'gray',
}

/** The visit panel's "Wiadomości": what the client got about this visit and the thank-you. */
export function VisitMessages({ booking }: { booking: Booking }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const queryClient = useQueryClient()
  const [error, setError] = useState<string>()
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
  const { messages: rows, after_visit: planned } = messages.data
  const canAct = mayMessage(booking, me)
  const when = (moment: string) => messageTime(dayjs(moment))
  const rowDetail = (row: VisitMessage): string => {
    if (row.status === 'scheduled') return t('visitMessages.at', { when: when(row.due_at) })
    if (row.status === 'delivered' && row.delivered_at) {
      return t('visitMessages.deliveredAt', { when: when(row.delivered_at) })
    }
    if ((row.status === 'sent' || row.status === 'delivered') && row.sent_at) {
      return t('visitMessages.sentAt', { when: when(row.sent_at) })
    }
    return row.error || when(row.created_at)
  }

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
      <Text fw={600}>{t('visitMessages.title')}</Text>
      {rows.map((row) => (
        <Row
          key={row.id}
          color={STATUS_COLORS[row.status]}
          title={`${t(`visitMessages.kinds.${row.kind}`)} ${t(`messaging.channels.${row.channel}`)} · ${t(`visitMessages.statuses.${row.status}`)}`}
          detail={rowDetail(row)}
        >
          {row.kind === 'after_visit' &&
            // A skipped one can still go by hand (the API says when it cannot, e.g. no consent);
            // one that is due already goes with the next run of the outbox.
            actions(
              row.status === 'skipped' ||
                (row.status === 'scheduled' && dayjs(row.due_at).isAfter(dayjs())),
              row.status === 'scheduled',
            )}
        </Row>
      ))}
      {planned && (
        <Row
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
        </Row>
      )}
      {rows.length === 0 && !planned && (
        <Text size="sm" c="dimmed">
          {t('visitMessages.none')}
        </Text>
      )}
      {error && <Alert color="red">{error}</Alert>}
    </Stack>
  )
}

type RowProps = { color: string; title: string; detail: string; children?: ReactNode }

function Row({ color, title, detail, children }: RowProps) {
  return (
    <Paper bg="gray.0" radius="md" px="sm" py={8}>
      <Group gap="sm" align="flex-start" wrap="nowrap">
        <Badge circle size="xs" color={color} mt={6} />
        <Stack gap={0} style={{ flex: 1 }}>
          <Text size="sm" fw={600}>
            {title}
          </Text>
          <Text size="xs" c="dimmed">
            {detail}
          </Text>
          {children}
        </Stack>
      </Group>
    </Paper>
  )
}
