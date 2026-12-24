import {
  Alert,
  Badge,
  Button,
  Center,
  Drawer,
  Group,
  Loader,
  Modal,
  Paper,
  SegmentedControl,
  Stack,
  Table,
  Text,
  Title,
  UnstyledButton,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconHistory } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import {
  useClientsConsentHistoryList,
  useClientsPartialUpdate,
} from '../../api/generated/clients/clients'
import type { Client, Consent, ConsentSourceEnum } from '../../api/generated/model'
import { formatDate, formatDateTime, formatPersonName } from '../../lib/format'
import { CONSENT_KINDS, consentKey } from './clients'
import { HealthConsent } from './HealthConsent'
import { useRefreshClients } from './queries'

// Sources a person can choose; import and online answers come from the system.
const PICKABLE_SOURCES = ['reception', 'form'] as const satisfies readonly ConsentSourceEnum[]

type Change = { consent: Consent; granted: boolean }

/** "Zgody" on the client card: the current answers, a change with its source, the history. */
export function ConsentsSection({ client, canManage }: { client: Client; canManage: boolean }) {
  const { t } = useTranslation()
  const [change, setChange] = useState<Change>()
  const [historyOpened, historyState] = useDisclosure()
  const consents = new Map((client.consents ?? []).map((consent) => [consentKey(consent), consent]))
  const newest = (client.consents ?? [])
    .filter((consent) => consent.recorded_at)
    .sort((a, b) => (b.recorded_at ?? '').localeCompare(a.recorded_at ?? ''))[0]

  return (
    <Paper withBorder p="lg">
      <Group justify="space-between" mb="sm">
        <Title order={2} size="h4">
          {t('clients.card.consents')}
        </Title>
        <Button
          variant="subtle"
          size="xs"
          leftSection={<IconHistory size={16} />}
          onClick={historyState.open}
        >
          {t('clients.card.consentHistory')}
        </Button>
      </Group>
      <Table verticalSpacing="xs">
        <Table.Thead>
          <Table.Tr>
            <Table.Th />
            <Table.Th>{t('clients.consents.notifications')}</Table.Th>
            <Table.Th>{t('clients.consents.marketing')}</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {(['sms', 'email'] as const).map((channel) => (
            <Table.Tr key={channel}>
              <Table.Td fw={600}>{t(`clients.consents.${channel}`)}</Table.Td>
              {CONSENT_KINDS.filter((kind) => kind.channel === channel).map((kind) => {
                const consent = consents.get(consentKey(kind))
                return (
                  <Table.Td key={consentKey(kind)}>
                    {consent && (
                      <ConsentPill
                        consent={consent}
                        canManage={canManage}
                        onClick={() => setChange({ consent, granted: !consent.granted })}
                      />
                    )}
                  </Table.Td>
                )
              })}
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      <Text size="xs" c="dimmed" mt="sm">
        {newest?.source
          ? t('clients.card.consentsSource', {
              source: t(`clients.consentSources.${newest.source}`),
              date: formatDate(newest.recorded_at!),
            })
          : t('clients.card.noConsents')}{' '}
        {t('clients.card.consentsHint')}
      </Text>
      <HealthConsent client={client} canManage={canManage} />

      <ConsentChangeModal client={client} change={change} onClose={() => setChange(undefined)} />
      <ConsentHistoryDrawer client={client} opened={historyOpened} onClose={historyState.close} />
    </Paper>
  )
}

function ConsentPill({
  consent,
  canManage,
  onClick,
}: {
  consent: Consent
  canManage: boolean
  onClick: () => void
}) {
  const { t } = useTranslation()
  const pill = (
    <Badge color={consent.granted ? 'brand' : 'gray'} variant="light" size="lg" radius="xl">
      {consent.granted ? t('clients.consents.yes') : t('clients.consents.no')}
    </Badge>
  )
  const label = t('clients.consents.change', {
    channel: t(`clients.consents.${consent.channel}`),
    purpose: t(`clients.consents.${consent.purpose}`),
  })
  return canManage ? (
    <UnstyledButton data-touch onClick={onClick} aria-label={label} title={label}>
      {pill}
    </UnstyledButton>
  ) : (
    pill
  )
}

function ConsentChangeModal({
  client,
  change,
  onClose,
}: {
  client: Client
  change: Change | undefined
  onClose: () => void
}) {
  const { t } = useTranslation()
  const refresh = useRefreshClients()
  const [source, setSource] = useState<(typeof PICKABLE_SOURCES)[number]>('reception')
  const [error, setError] = useState<string>()
  const update = useClientsPartialUpdate({ mutation: { meta: { errorHandledInline: true } } })

  const save = () => {
    if (!change) return
    setError(undefined)
    const { channel, purpose } = change.consent
    update.mutate(
      {
        id: client.id,
        data: { consents: [{ channel, purpose, granted: change.granted, source }] },
      },
      {
        onSuccess: () => {
          notifications.show({ color: 'green', message: t('clients.card.consentSaved') })
          void refresh()
          onClose()
        },
        onError: (problem) => {
          const messages = apiErrorMessages(problem)
          setError(messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'))
        },
      },
    )
  }

  return (
    <Modal opened={change !== undefined} onClose={onClose} title={t('clients.card.changeConsent')}>
      {change && (
        <Stack>
          <Text>
            {t('clients.consents.label', {
              channel: t(`clients.consents.${change.consent.channel}`),
              purpose: t(`clients.consents.${change.consent.purpose}`),
            })}
            :{' '}
            <Text span fw={600}>
              {change.granted ? t('clients.consents.yes') : t('clients.consents.no')}
            </Text>
          </Text>
          <Stack gap={4}>
            <Text size="sm" fw={500}>
              {t('clients.card.consentSource')}
            </Text>
            <SegmentedControl
              value={source}
              onChange={(value) => setSource(value as typeof source)}
              data={PICKABLE_SOURCES.map((value) => ({
                value,
                label: t(`clients.consentSources.${value}`),
              }))}
            />
          </Stack>
          {error && <Alert color="red">{error}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              {t('common.cancel')}
            </Button>
            <Button loading={update.isPending} onClick={save} data-autofocus>
              {t('common.save')}
            </Button>
          </Group>
        </Stack>
      )}
    </Modal>
  )
}

function ConsentHistoryDrawer({
  client,
  opened,
  onClose,
}: {
  client: Client
  opened: boolean
  onClose: () => void
}) {
  const { t } = useTranslation()
  const history = useClientsConsentHistoryList(client.id, { query: { enabled: opened } })

  return (
    <Drawer
      opened={opened}
      onClose={onClose}
      position="right"
      title={t('clients.card.consentHistory')}
    >
      {history.isError ? (
        <Alert color="red">{t('history.loadFailed')}</Alert>
      ) : history.isPending ? (
        <Center p="xl">
          <Loader />
        </Center>
      ) : history.data.length === 0 ? (
        <Text c="dimmed">{t('clients.card.noConsents')}</Text>
      ) : (
        <Stack gap="sm">
          {history.data.map((consent, index) => (
            <Stack key={index} gap={0}>
              <Text size="sm">
                {t('clients.consents.label', {
                  channel: t(`clients.consents.${consent.channel}`),
                  purpose: t(`clients.consents.${consent.purpose}`),
                })}
                :{' '}
                <Text span fw={600}>
                  {consent.granted ? t('clients.consents.yes') : t('clients.consents.no')}
                </Text>
              </Text>
              <Text size="xs" c="dimmed">
                {consent.recorded_at && formatDateTime(consent.recorded_at)}
                {consent.source && ` · ${t(`clients.consentSources.${consent.source}`)}`}
                {consent.recorded_by && ` · ${formatPersonName(consent.recorded_by)}`}
              </Text>
            </Stack>
          ))}
        </Stack>
      )}
    </Drawer>
  )
}
