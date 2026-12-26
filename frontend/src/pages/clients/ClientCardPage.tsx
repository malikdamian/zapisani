import {
  Alert,
  Anchor,
  Badge,
  Button,
  Center,
  CopyButton,
  Group,
  Loader,
  Menu,
  Paper,
  SimpleGrid,
  Stack,
  Tabs,
  Text,
  Title,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import {
  IconAlertTriangle,
  IconArchive,
  IconArrowMerge,
  IconCalendarPlus,
  IconCheck,
  IconCopy,
  IconDownload,
  IconArrowLeft,
  IconPencil,
  IconPhone,
  IconRestore,
  IconUserX,
  IconWorldOff,
} from '@tabler/icons-react'
import type { ReactNode } from 'react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router'

import { ApiError } from '../../api/client'
import { useDownload } from '../../api/download'
import {
  getClientsDataCopyRetrieveUrl,
  useClientsHistoryList,
  useClientsPartialUpdate,
  useClientsRetrieve,
  useClientsSourcesList,
  useClientsTagsList,
} from '../../api/generated/clients/clients'
import type { Client } from '../../api/generated/model'
import { MoreButton } from '../../components/MoreButton'
import { useStaffMembersList } from '../../api/generated/staff/staff'
import { useCurrentUser } from '../../auth/useMe'
import { HistoryTimeline } from '../../components/HistoryDrawer'
import { hasAnyPermission } from '../../layout/modules'
import { formatDate, formatPhone, formatRate } from '../../lib/format'
import { ClientModal } from './ClientModal'
import { VisitModal } from '../calendar/VisitModal'
import { ClientWaitlist } from '../calendar/waitlist/ClientWaitlist'
import type { WaitlistDraft } from '../calendar/waitlist/waitlist'
import { WaitlistModal } from '../calendar/waitlist/WaitlistModal'
import { canBook } from '../calendar/visitForm'
import { ClientCounters, ClientVisitsTab } from './ClientVisits'
import { MergeModal } from './MergeModal'
import { OnlineBlockAlert, OnlineBlockModal } from './OnlineBlock'
import { birthdayLabel, clientName } from './clients'
import { ClientTags } from './ClientTags'
import { ClientMessages } from './ClientMessages'
import { ClientPackages } from './ClientPackages'
import { ClientTreatments } from './ClientTreatments'
import { ConsentsSection } from './ConsentsSection'
import { RemoveDataModal } from './RemoveDataModal'
import { useRefreshClients } from './queries'

/** The client card at /clients/:clientId: alert, contact, data, consents and history. */
export function ClientCardPage() {
  const { t } = useTranslation()
  const { clientId } = useParams()
  const id = Number(clientId)
  const client = useClientsRetrieve(id, { query: { enabled: Number.isInteger(id) && id > 0 } })

  if (client.isPending) {
    return (
      <Center p="xl">
        <Loader />
      </Center>
    )
  }
  if (client.isError) {
    const missing = client.error instanceof ApiError && client.error.status === 404
    return (
      <Stack>
        <BackLink />
        <Alert color={missing ? 'yellow' : 'red'}>
          <Group justify="space-between">
            {missing ? t('clients.card.notFound') : t('clients.card.loadFailed')}
            {!missing && (
              <Button variant="white" color="red" size="xs" onClick={() => void client.refetch()}>
                {t('common.retry')}
              </Button>
            )}
          </Group>
        </Alert>
      </Stack>
    )
  }
  return <ClientCard client={client.data} />
}

function BackLink() {
  const { t } = useTranslation()
  return (
    <Anchor component={Link} to="/clients" size="sm">
      <Group gap={4}>
        <IconArrowLeft size={14} />
        {t('modules.clients')}
      </Group>
    </Anchor>
  )
}

function ClientCard({ client }: { client: Client }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const canManage = me.permissions.includes('manage_clients')
  const navigate = useNavigate()
  const refresh = useRefreshClients()
  const tags = useClientsTagsList()
  const history = useClientsHistoryList(client.id)
  const [editOpened, editState] = useDisclosure()
  const [mergeOpened, mergeState] = useDisclosure()
  const [removeOpened, removeState] = useDisclosure()
  const [blockOpened, blockState] = useDisclosure()
  const download = useDownload()
  const removed = Boolean(client.data_removed_at)
  const canEdit = canManage && !removed
  const canExport = me.permissions.includes('export_data') && !removed
  const canRemove = me.permissions.includes('remove_client_data') && !removed
  const opensTreatments = hasAnyPermission(me.permissions, [
    'treatment_records',
    'remove_client_data',
  ])
  const [bookOpened, bookState] = useDisclosure()
  const bookable = canBook(me)
  const [waitlist, setWaitlist] = useState<WaitlistDraft | null>(null)
  const archive = useClientsPartialUpdate({
    mutation: {
      onSuccess: (saved) => {
        const key = saved.is_archived ? 'archived' : 'restored'
        notifications.show({
          color: 'green',
          message: t(`clients.notifications.${key}`, { name: clientName(saved) }),
        })
        void refresh()
      },
    },
  })
  const tagsById = new Map((tags.data ?? []).map((tag) => [tag.id, tag]))

  return (
    <Stack>
      <BackLink />
      <Paper withBorder p="lg">
        <Stack gap="md">
          <Group justify="space-between" align="flex-start">
            <Stack gap={6}>
              <Group gap="xs">
                <Title order={1} size="h2">
                  {clientName(client)}
                </Title>
                {client.is_archived && (
                  <Badge color="gray" variant="light">
                    {t('clients.archived')}
                  </Badge>
                )}
              </Group>
              <Group gap="md">
                {client.phone ? (
                  <Anchor href={`tel:${client.phone}`} fw={600}>
                    {formatPhone(client.phone)}
                  </Anchor>
                ) : (
                  <Text c="dimmed">{t('clients.noPhone')}</Text>
                )}
                {client.email && (
                  <Anchor href={`mailto:${client.email}`} c="dark">
                    {client.email}
                  </Anchor>
                )}
                <ClientTags ids={client.tags ?? []} tags={tagsById} />
              </Group>
            </Stack>
            <Group gap="xs">
              {bookable && !client.merged_into && !client.is_archived && (
                <>
                  <Button leftSection={<IconCalendarPlus size={16} />} onClick={bookState.open}>
                    {t('clients.card.book')}
                  </Button>
                  <Button variant="default" onClick={() => setWaitlist({ client })}>
                    {t('waitlist.fromVisit')}
                  </Button>
                </>
              )}
              {(canEdit || canExport || canRemove) && (
                <Group gap="xs">
                  {canEdit && (
                    <Button
                      variant="default"
                      leftSection={<IconPencil size={16} />}
                      onClick={editState.open}
                    >
                      {t('clients.card.edit')}
                    </Button>
                  )}
                  {!client.merged_into && (
                    <Menu position="bottom-end" withinPortal>
                      <Menu.Target>
                        <MoreButton label={t('clients.card.menu', { name: clientName(client) })} />
                      </Menu.Target>
                      <Menu.Dropdown>
                        {canEdit && !client.is_archived && (
                          <Menu.Item
                            leftSection={<IconArrowMerge size={16} />}
                            onClick={mergeState.open}
                          >
                            {t('clients.card.merge')}
                          </Menu.Item>
                        )}
                        {canEdit && !client.online_block && (
                          <Menu.Item
                            leftSection={<IconWorldOff size={16} />}
                            onClick={blockState.open}
                          >
                            {t('clients.onlineBlock.block')}
                          </Menu.Item>
                        )}
                        {canExport && (
                          <Menu.Item
                            leftSection={<IconDownload size={16} />}
                            disabled={download.isPending}
                            onClick={() =>
                              download.mutate(getClientsDataCopyRetrieveUrl(client.id))
                            }
                          >
                            {t('clients.card.dataCopy')}
                          </Menu.Item>
                        )}
                        {canEdit && (
                          <Menu.Item
                            color={client.is_archived ? undefined : 'red'}
                            leftSection={
                              client.is_archived ? (
                                <IconRestore size={16} />
                              ) : (
                                <IconArchive size={16} />
                              )
                            }
                            disabled={archive.isPending}
                            onClick={() =>
                              archive.mutate({
                                id: client.id,
                                data: { is_archived: !client.is_archived },
                              })
                            }
                          >
                            {client.is_archived ? t('common.restore') : t('common.archive')}
                          </Menu.Item>
                        )}
                        {canRemove && (
                          <>
                            <Menu.Divider />
                            <Menu.Item
                              color="red"
                              leftSection={<IconUserX size={16} />}
                              onClick={removeState.open}
                            >
                              {t('clients.card.removeData')}
                            </Menu.Item>
                          </>
                        )}
                      </Menu.Dropdown>
                    </Menu>
                  )}
                </Group>
              )}
            </Group>
          </Group>

          {client.data_removed_at && (
            <Alert color="gray">
              {t('clients.card.dataRemoved', { date: formatDate(client.data_removed_at) })}
            </Alert>
          )}

          {client.merged_into && (
            <Alert color="gray">
              {t('clients.card.merged')}{' '}
              <Anchor component={Link} to={`/clients/${client.merged_into}`}>
                {t('clients.card.openKept')}
              </Anchor>
            </Alert>
          )}

          {client.alert && (
            <Alert color="orange" icon={<IconAlertTriangle size={20} />} title={t('clients.alert')}>
              <Text style={{ whiteSpace: 'pre-line' }}>{client.alert}</Text>
              <Text size="xs" mt={4} c="orange.9">
                {t('clients.form.alertHint')}
              </Text>
            </Alert>
          )}

          <OnlineBlockAlert client={client} canEdit={canEdit} />

          <ClientCounters client={client} />
        </Stack>
      </Paper>

      {bookable && <ClientWaitlist client={client} />}
      <ClientPackages client={client} />

      <Tabs defaultValue="visits" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="visits">{t('clients.card.tabs.visits')}</Tabs.Tab>
          {opensTreatments && (
            <Tabs.Tab value="treatments">{t('clients.card.tabs.treatments')}</Tabs.Tab>
          )}
          <Tabs.Tab value="messages">{t('clients.card.tabs.messages')}</Tabs.Tab>
          <Tabs.Tab value="data">{t('clients.card.tabs.data')}</Tabs.Tab>
          <Tabs.Tab value="history">{t('clients.card.tabs.history')}</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="data" pt="md">
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <DataSection client={client} />
            <ConsentsSection client={client} canManage={canEdit} />
          </SimpleGrid>
        </Tabs.Panel>
        <Tabs.Panel value="visits" pt="md">
          <ClientVisitsTab client={client} />
        </Tabs.Panel>
        <Tabs.Panel value="treatments" pt="md">
          <ClientTreatments client={client} />
        </Tabs.Panel>
        <Tabs.Panel value="messages" pt="md">
          <ClientMessages client={client} />
        </Tabs.Panel>
        <Tabs.Panel value="history" pt="md">
          <Paper withBorder p="lg">
            <HistoryTimeline history={history} />
          </Paper>
        </Tabs.Panel>
      </Tabs>

      <VisitModal opened={bookOpened} draft={{ client }} onClose={bookState.close} />
      <OnlineBlockModal opened={blockOpened} client={client} onClose={blockState.close} />
      <RemoveDataModal opened={removeOpened} client={client} onClose={removeState.close} />
      <WaitlistModal draft={waitlist} onClose={() => setWaitlist(null)} />
      <MergeModal
        opened={mergeOpened}
        kept={client}
        onClose={mergeState.close}
        onMerged={(kept) => {
          mergeState.close()
          void navigate(`/clients/${kept.id}`)
        }}
      />
      <ClientModal
        opened={editOpened}
        client={client}
        tags={tags.data ?? []}
        readOnly={!canEdit}
        onClose={editState.close}
        onOpenClient={(other) => {
          editState.close()
          void navigate(`/clients/${other.id}`)
        }}
      />
    </Stack>
  )
}

function DataSection({ client }: { client: Client }) {
  const { t } = useTranslation()
  const sources = useClientsSourcesList()
  const staff = useStaffMembersList()
  const source = sources.data?.find((item) => item.id === client.referral_source)
  const lastStaff = staff.data?.find((person) => person.id === client.legacy_last_staff)
  const address = [client.address, [client.postal_code, client.city].filter(Boolean).join(' ')]
    .filter(Boolean)
    .join(', ')
  const discounts =
    Number(client.service_discount_pct) || Number(client.product_discount_pct)
      ? t('clients.card.discounts', {
          services: formatRate(client.service_discount_pct ?? 0),
          products: formatRate(client.product_discount_pct ?? 0),
        })
      : ''
  const lastVisit = [
    client.last_visit_at && formatDate(client.last_visit_at),
    // The staff of the last visit is known only when it is the Beautymanago one.
    client.last_visit_at === client.legacy_last_visit_at &&
      (lastStaff ? clientName(lastStaff) : client.legacy_last_staff_text),
  ]
    .filter(Boolean)
    .join(', ')
  const since = client.external_id
    ? t('clients.card.sinceImported', {
        date: formatDate(client.created_at),
        code: client.external_id,
      })
    : formatDate(client.created_at)

  const rows: [string, ReactNode][] = [
    [
      t('clients.form.phone'),
      client.phone && (
        <Contact text={formatPhone(client.phone)} copy={client.phone} call={client.phone} />
      ),
    ],
    [t('clients.form.email'), client.email && <Contact text={client.email} copy={client.email} />],
    [t('clients.card.birthday'), birthdayLabel(client)],
    [t('clients.form.gender'), client.gender ? t(`clients.genders.${client.gender}`) : ''],
    [t('clients.form.extraContact'), client.extra_contact],
    [t('clients.form.address'), address],
    [t('clients.form.source'), source?.name],
    [
      t('clients.form.referredBy'),
      client.referred_by_client ? (
        <Anchor component={Link} to={`/clients/${client.referred_by_client.id}`}>
          {clientName(client.referred_by_client)}
        </Anchor>
      ) : (
        client.referred_by_text
      ),
    ],
    [t('clients.card.discount'), discounts],
    [t('clients.form.notes'), client.notes],
    [t('clients.card.lastVisit'), lastVisit],
    [t('clients.card.since'), since],
  ]

  return (
    <Paper withBorder p="lg">
      <Title order={2} size="h4" mb="sm">
        {t('clients.card.data')}
      </Title>
      <Stack gap="xs">
        {rows
          .filter(([, value]) => value)
          .map(([label, value]) => (
            <Group key={label} gap="md" align="flex-start" wrap="nowrap">
              <Text c="dimmed" w={160} style={{ flex: 'none' }}>
                {label}
              </Text>
              <Text component="div" style={{ whiteSpace: 'pre-line', minWidth: 0 }}>
                {value}
              </Text>
            </Group>
          ))}
      </Stack>
    </Paper>
  )
}

/** A phone or e-mail with "Zadzwoń" (phones only) and "Kopiuj" (UI review C7). */
function Contact({ text, copy, call }: { text: string; copy: string; call?: string }) {
  const { t } = useTranslation()
  return (
    <Group gap="xs" wrap="wrap">
      <Text>{text}</Text>
      {call && (
        <Button
          component="a"
          href={`tel:${call}`}
          size="compact-sm"
          variant="light"
          leftSection={<IconPhone size={16} />}
        >
          {t('clients.card.call')}
        </Button>
      )}
      <CopyButton value={copy}>
        {({ copied, copy: copyValue }) => (
          <Button
            size="compact-sm"
            variant="subtle"
            leftSection={copied ? <IconCheck size={16} /> : <IconCopy size={16} />}
            onClick={copyValue}
          >
            {copied ? t('clients.card.copied') : t('clients.card.copy')}
          </Button>
        )}
      </CopyButton>
    </Group>
  )
}
