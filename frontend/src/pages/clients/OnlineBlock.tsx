import { Alert, Button, Group, Modal, Stack, Text, TextInput } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconWorldOff } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import {
  useClientsOnlineBlockCreate,
  useClientsOnlineBlockDestroy,
} from '../../api/generated/clients/clients'
import type { Client } from '../../api/generated/model'
import { formatDate, formatPersonName } from '../../lib/format'
import { useRefreshClients } from './queries'

const MAX_REASON = 200

/** Why she cannot book online, since when and who decided (ONL-3). */
export function OnlineBlockAlert({ client, canEdit }: { client: Client; canEdit: boolean }) {
  const { t } = useTranslation()
  const refresh = useRefreshClients()
  const unblock = useClientsOnlineBlockDestroy({
    mutation: {
      onSuccess: () => {
        notifications.show({ color: 'green', message: t('clients.onlineBlock.unblocked') })
        void refresh()
      },
    },
  })
  const block = client.online_block
  if (!block) return null
  const author = block.blocked_by ? formatPersonName(block.blocked_by) : t('history.system')
  return (
    <Alert color="red" icon={<IconWorldOff size={20} />} title={t('clients.onlineBlock.title')}>
      <Text>{block.reason}</Text>
      <Group justify="space-between" mt={4}>
        <Text size="xs">
          {formatDate(block.blocked_at)} · {author}
        </Text>
        {canEdit && (
          <Button
            size="xs"
            variant="default"
            loading={unblock.isPending}
            onClick={() => unblock.mutate({ id: client.id })}
          >
            {t('clients.onlineBlock.unblock')}
          </Button>
        )}
      </Group>
    </Alert>
  )
}

type Props = { opened: boolean; client: Client; onClose: () => void }

export function OnlineBlockModal({ opened, client, onClose }: Props) {
  const { t } = useTranslation()
  return (
    <Modal opened={opened} onClose={onClose} title={t('clients.onlineBlock.block')}>
      <BlockForm client={client} onClose={onClose} />
    </Modal>
  )
}

function BlockForm({ client, onClose }: Omit<Props, 'opened'>) {
  const { t } = useTranslation()
  const refresh = useRefreshClients()
  const [reason, setReason] = useState('')
  const block = useClientsOnlineBlockCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: () => {
        notifications.show({ color: 'green', message: t('clients.onlineBlock.blocked') })
        void refresh()
        onClose()
      },
    },
  })
  const errors = apiErrorMessages(block.error)

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        block.mutate({ id: client.id, data: { reason: reason.trim() } })
      }}
    >
      <Stack>
        <Text size="sm">{t('clients.onlineBlock.explain')}</Text>
        {errors.message && <Alert color="red">{errors.message}</Alert>}
        <TextInput
          label={t('clients.onlineBlock.reason')}
          description={t('clients.onlineBlock.reasonHint')}
          required
          data-autofocus
          autoComplete="off"
          maxLength={MAX_REASON}
          value={reason}
          error={errors.fields.reason}
          onChange={(event) => setReason(event.currentTarget.value)}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" color="red" disabled={!reason.trim()} loading={block.isPending}>
            {t('clients.onlineBlock.submit')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
