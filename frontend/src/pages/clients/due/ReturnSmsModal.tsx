import { Alert, Badge, Button, Group, Modal, Paper, Skeleton, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import {
  useMessagingReturnsCreate,
  useMessagingReturnsRetrieve,
} from '../../../api/generated/messaging/messaging'
import type { BookingClient } from '../../../api/generated/model'
import { formatDate, formatDateTime, formatMoney, formatPhone } from '../../../lib/format'
import { clientName } from '../clients'

type Props = { client: BookingClient | null; onClose: () => void }

/** "Wyślij SMS" of the list (RET-6): the invitation as it goes, before it is sent. */
export function ReturnSmsModal({ client, onClose }: Props) {
  const { t } = useTranslation()
  return (
    <Modal
      opened={client !== null}
      onClose={onClose}
      title={t('sendMessage.title.sms', { name: client ? clientName(client) : '' })}
    >
      {client && <ReturnSms client={client} onClose={onClose} />}
    </Modal>
  )
}

function ReturnSms({ client, onClose }: { client: BookingClient; onClose: () => void }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const preview = useMessagingReturnsRetrieve(client.id, {
    query: { gcTime: 0, retry: false, meta: { errorHandledInline: true } },
  })
  const send = useMessagingReturnsCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (message) => {
        void queryClient.invalidateQueries({
          predicate: ({ queryKey }) =>
            ['/api/returns/', '/api/messaging/'].some((path) =>
              String(queryKey[0]).startsWith(path),
            ),
        })
        const went = message.status === 'sent'
        // Waiting without an error: only for the end of the quiet hours.
        const waits = message.status === 'scheduled' && !message.error
        notifications.show({
          color: went || waits ? 'green' : 'orange',
          message: went
            ? t('sendMessage.sent', { to: formatPhone(message.recipient) })
            : waits
              ? t('clients.due.smsModal.planned', { date: formatDateTime(message.due_at) })
              : message.status === 'scheduled'
                ? t('sendMessage.retrying')
                : t('clients.due.smsModal.failed', { reason: message.error }),
        })
        onClose()
      },
    },
  })
  const failed = send.error ?? preview.error
  const error = failed && (apiErrorMessages(failed).message ?? t('errors.generic'))
  const shown = preview.data

  return (
    <Stack gap="sm">
      {preview.isPending && <Skeleton h={140} />}
      {shown && (
        <>
          {shown.to && (
            <Text size="sm" c="dimmed">
              {formatPhone(shown.to)}
            </Text>
          )}
          <Paper radius="lg" p="sm" bg="gray.1" style={{ whiteSpace: 'pre-wrap' }}>
            <Text size="sm">{shown.text}</Text>
          </Paper>
          <Badge
            size="lg"
            variant="light"
            color={shown.sms.parts > 1 ? 'orange' : 'green'}
            tt="none"
          >
            {t('messaging.templates.count', {
              characters: shown.sms.characters,
              parts: shown.sms.parts,
              cost: formatMoney(shown.sms.cost),
            })}
          </Badge>
          {shown.recent_promotion_at && (
            <Alert color="orange" variant="light" p="xs">
              {t('clients.due.smsModal.recentPromotion', {
                date: formatDate(shown.recent_promotion_at),
              })}
            </Alert>
          )}
          {shown.goes_at && (
            <Text size="sm" c="dimmed">
              {t('clients.due.smsModal.quiet', { date: formatDateTime(shown.goes_at) })}
            </Text>
          )}
          {shown.problem && (
            <Alert color="red" variant="light" p="xs">
              {shown.problem}
            </Alert>
          )}
        </>
      )}
      {error && <Alert color="red">{error}</Alert>}
      <Group justify="flex-end" gap="xs">
        <Button variant="default" onClick={onClose}>
          {t('common.cancel')}
        </Button>
        <Button
          loading={send.isPending}
          disabled={!shown || Boolean(shown.problem)}
          onClick={() => send.mutate({ clientId: client.id })}
        >
          {t('sendMessage.send.sms')}
        </Button>
      </Group>
    </Stack>
  )
}
