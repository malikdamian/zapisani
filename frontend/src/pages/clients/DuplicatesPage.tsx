import {
  Alert,
  Anchor,
  Badge,
  Button,
  Center,
  Group,
  Loader,
  Paper,
  SimpleGrid,
  Stack,
  Text,
  Title,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconArrowLeft } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useSearchParams } from 'react-router'

import {
  useClientsDuplicatesDismissCreate,
  useClientsDuplicatesList,
} from '../../api/generated/clients/clients'
import type { Client, DuplicatePair } from '../../api/generated/model'
import { useCurrentUser } from '../../auth/useMe'
import { formatDate, formatPhone } from '../../lib/format'
import { clientName } from './clients'
import { MergeModal } from './MergeModal'
import { useRefreshClients } from './queries'

/** Klienci > Duplikaty: pairs that may be one person, to merge or to mark as different. */
export function DuplicatesPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const canManage = me.permissions.includes('manage_clients')
  const navigate = useNavigate()
  const refresh = useRefreshClients()
  const duplicates = useClientsDuplicatesList()
  // A link from an online visit shows only the pairs with that client.
  const [params] = useSearchParams()
  const client = Number(params.get('client')) || null
  const pairs = (duplicates.data ?? []).filter(
    (pair) => client === null || pair.first.id === client || pair.second.id === client,
  )
  const [merging, setMerging] = useState<DuplicatePair>()
  const dismiss = useClientsDuplicatesDismissCreate({
    mutation: {
      onSuccess: () => {
        notifications.show({ color: 'green', message: t('clients.duplicates.dismissed') })
        void refresh()
      },
    },
  })

  return (
    <Stack>
      <Anchor component={Link} to="/clients" size="sm">
        <Group gap={4}>
          <IconArrowLeft size={14} />
          {t('modules.clients')}
        </Group>
      </Anchor>
      <Title order={1} size="h2">
        {t('clients.duplicates.title')}
      </Title>
      <Text c="dimmed">{t('clients.duplicates.description')}</Text>
      {client !== null && (
        <Anchor component={Link} to="/clients/duplicates" size="sm">
          {t('clients.duplicates.showAll')}
        </Anchor>
      )}

      {duplicates.isPending ? (
        <Center p="xl">
          <Loader />
        </Center>
      ) : duplicates.isError ? (
        <Alert color="red">
          <Group justify="space-between">
            {t('clients.duplicates.loadFailed')}
            <Button variant="white" color="red" size="xs" onClick={() => void duplicates.refetch()}>
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      ) : pairs.length === 0 ? (
        <Text c="dimmed">{t('clients.duplicates.empty')}</Text>
      ) : (
        pairs.map((pair) => (
          <Paper key={`${pair.first.id}-${pair.second.id}`} withBorder p="md">
            <Stack gap="sm">
              <Group justify="space-between">
                <Badge color="yellow" variant="light">
                  {t(`clients.duplicates.reasons.${pair.reason}`)}
                </Badge>
                {canManage && (
                  <Group gap="xs">
                    <Button
                      variant="default"
                      size="xs"
                      loading={dismiss.isPending}
                      onClick={() =>
                        dismiss.mutate({ data: { first: pair.first.id, second: pair.second.id } })
                      }
                    >
                      {t('clients.duplicates.dismiss')}
                    </Button>
                    <Button size="xs" onClick={() => setMerging(pair)}>
                      {t('clients.duplicates.merge')}
                    </Button>
                  </Group>
                )}
              </Group>
              <SimpleGrid cols={{ base: 1, sm: 2 }}>
                <ClientSummary client={pair.first} />
                <ClientSummary client={pair.second} />
              </SimpleGrid>
            </Stack>
          </Paper>
        ))
      )}

      <MergeModal
        opened={merging !== undefined}
        kept={merging?.first}
        other={merging?.second}
        onClose={() => setMerging(undefined)}
        onMerged={(kept) => {
          setMerging(undefined)
          void navigate(`/clients/${kept.id}`)
        }}
      />
    </Stack>
  )
}

function ClientSummary({ client }: { client: Client }) {
  const { t } = useTranslation()
  return (
    <Stack gap={2}>
      <Anchor component={Link} to={`/clients/${client.id}`} fw={600}>
        {clientName(client)}
      </Anchor>
      <Text size="sm">{client.phone ? formatPhone(client.phone) : t('clients.noPhone')}</Text>
      {client.email && <Text size="sm">{client.email}</Text>}
      <Text size="xs" c="dimmed">
        {client.external_id
          ? t('clients.card.sinceImported', {
              date: formatDate(client.created_at),
              code: client.external_id,
            })
          : t('clients.duplicates.since', { date: formatDate(client.created_at) })}
      </Text>
    </Stack>
  )
}
