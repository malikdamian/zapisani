import { Alert, Badge, Button, Group, Paper, Skeleton, Stack, Text } from '@mantine/core'
import { IconCheck, IconX } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useMessagingClientsRetrieve } from '../../api/generated/messaging/messaging'
import type { Client } from '../../api/generated/model'
import { useCurrentUser } from '../../auth/useMe'
import { MESSAGE_COLORS, useMessageLabels } from '../messages/messageLabels'
import { MessageRow } from '../messages/MessageRow'
import { SendMessageModal } from '../messages/send/SendMessageModal'
import { clientName } from './clients'

type Channel = 'sms' | 'email'

/** The client card's "Wiadomości": what she was sent, her consents and a manual message. */
export function ClientMessages({ client }: { client: Client }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const labels = useMessageLabels()
  const [sending, setSending] = useState<Channel | null>(null)
  const messages = useMessagingClientsRetrieve(client.id)
  const canSend =
    me.permissions.includes('manage_clients') || me.permissions.includes('manage_messaging')

  if (messages.isError) return <Alert color="red">{t('clientMessages.loadFailed')}</Alert>
  if (!messages.data) return <Skeleton h={120} />
  const { consents } = messages.data

  return (
    <Paper withBorder p="lg">
      <Stack gap="sm">
        <Group justify="space-between" gap="xs">
          <Group gap={6}>
            <Text size="sm" c="dimmed">
              {t('clientMessages.consents')}
            </Text>
            {(['sms', 'email'] as const).map((channel) => (
              <Badge
                key={channel}
                variant="light"
                color={consents[channel] ? 'green' : 'gray'}
                leftSection={consents[channel] ? <IconCheck size={14} /> : <IconX size={14} />}
              >
                {t(`messaging.channels.${channel}`)}
              </Badge>
            ))}
          </Group>
          {canSend && (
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
        {messages.data.messages.map((row) => (
          <MessageRow
            key={row.id}
            color={MESSAGE_COLORS[row.status]}
            title={labels.title(row)}
            detail={labels.detail(row)}
          >
            <Text size="sm" mt={4} style={{ whiteSpace: 'pre-line' }}>
              {row.text}
            </Text>
          </MessageRow>
        ))}
        {messages.data.messages.length === 0 && (
          <Text size="sm" c="dimmed">
            {t('clientMessages.none')}
          </Text>
        )}
      </Stack>
      <SendMessageModal
        opened={sending !== null}
        onClose={() => setSending(null)}
        channel={sending ?? 'sms'}
        clientName={clientName(client)}
        clientId={client.id}
      />
    </Paper>
  )
}
