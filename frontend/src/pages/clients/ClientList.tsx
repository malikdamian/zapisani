import {
  Badge,
  Group,
  Loader,
  Menu,
  Pagination,
  Paper,
  Stack,
  Text,
  UnstyledButton,
  VisuallyHidden,
} from '@mantine/core'
import {
  IconAlertTriangle,
  IconArchive,
  IconHistory,
  IconPencil,
  IconRestore,
} from '@tabler/icons-react'
import { DataTable } from 'mantine-datatable'
import { useTranslation } from 'react-i18next'

import type { Client, ClientTag } from '../../api/generated/model'
import { MoreButton } from '../../components/MoreButton'
import { formatDate, formatDateTime, formatPhone } from '../../lib/format'
import { CLIENT_ORDERS, type ClientOrder, clientName } from './clients'
import { ClientTags } from './ClientTags'

export type ClientActions = {
  /** Opens the client card. */
  open: (client: Client) => void
  edit: (client: Client) => void
  showHistory: (client: Client) => void
  setArchived: (client: Client, archived: boolean) => void
}

type Props = {
  clients: Client[]
  tags: Map<number, ClientTag>
  fetching: boolean
  canManage: boolean
  /** Selection for bulk actions; without it the rows cannot be selected. */
  selection?: { selected: Client[]; onChange: (clients: Client[]) => void }
  page: number
  total: number
  pageSize: number
  onPageChange: (page: number) => void
  order: ClientOrder
  onOrderChange: (order: ClientOrder) => void
  empty: string
  actions: ClientActions
}

/** A table on wider screens; cards on phones, without bulk selection. */
export function ClientList(props: Props) {
  return (
    <>
      <Stack visibleFrom="sm">
        <ClientTable {...props} />
      </Stack>
      <Stack hiddenFrom="sm" gap="xs">
        <ClientCards {...props} />
      </Stack>
    </>
  )
}

function Alert({ client }: { client: Client }) {
  const { t } = useTranslation()
  if (!client.alert) return null
  return (
    <Group gap={4} wrap="nowrap" c="orange.9" title={t('clients.alert')}>
      <IconAlertTriangle size={14} style={{ flex: 'none' }} aria-label={t('clients.alert')} />
      <Text size="xs" lineClamp={1}>
        {client.alert}
      </Text>
    </Group>
  )
}

function Phone({ client }: { client: Client }) {
  const { t } = useTranslation()
  if (!client.phone) {
    return (
      <Text size="sm" c="dimmed">
        {t('clients.noPhone')}
      </Text>
    )
  }
  return (
    <Group gap={6} wrap="nowrap">
      <Text size="sm" style={{ whiteSpace: 'nowrap' }}>
        {formatPhone(client.phone)}
      </Text>
      {client.same_phone.length > 0 && (
        <Badge
          color="yellow"
          variant="light"
          size="sm"
          style={{ flex: 'none' }}
          title={client.same_phone.map(clientName).join(', ')}
        >
          {t('clients.samePhone')}
        </Badge>
      )}
    </Group>
  )
}

function ArchivedBadge({ client }: { client: Client }) {
  const { t } = useTranslation()
  if (!client.is_archived) return null
  return (
    <Badge color="gray" variant="light" size="sm">
      {t('clients.archived')}
    </Badge>
  )
}

function RowMenu({
  client,
  canManage,
  actions,
}: {
  client: Client
  canManage: boolean
  actions: ClientActions
}) {
  const { t } = useTranslation()
  return (
    <Menu position="bottom-end" withinPortal>
      <Menu.Target>
        <MoreButton
          label={t('common.menu', { name: clientName(client) })}
          onClick={(event) => event.stopPropagation()}
        />
      </Menu.Target>
      <Menu.Dropdown onClick={(event) => event.stopPropagation()}>
        {canManage && (
          <Menu.Item leftSection={<IconPencil size={16} />} onClick={() => actions.edit(client)}>
            {t('clients.menu.edit')}
          </Menu.Item>
        )}
        <Menu.Item
          leftSection={<IconHistory size={16} />}
          onClick={() => actions.showHistory(client)}
        >
          {t('clients.menu.history')}
        </Menu.Item>
        {canManage && !client.merged_into && (
          <Menu.Item
            leftSection={client.is_archived ? <IconRestore size={16} /> : <IconArchive size={16} />}
            onClick={() => actions.setArchived(client, !client.is_archived)}
          >
            {client.is_archived ? t('common.restore') : t('common.archive')}
          </Menu.Item>
        )}
      </Menu.Dropdown>
    </Menu>
  )
}

function ClientTable({
  clients,
  tags,
  fetching,
  canManage,
  selection,
  page,
  total,
  pageSize,
  onPageChange,
  order,
  onOrderChange,
  empty,
  actions,
}: Props) {
  const { t } = useTranslation()

  return (
    <DataTable<Client>
      records={clients}
      fetching={fetching}
      minHeight={clients.length ? undefined : 180}
      noRecordsText={empty}
      withTableBorder
      borderRadius="md"
      highlightOnHover
      verticalSpacing="sm"
      onRowClick={({ record }) => actions.open(record)}
      selectedRecords={selection?.selected}
      onSelectedRecordsChange={selection?.onChange}
      allRecordsSelectionCheckboxProps={{ 'aria-label': t('clients.selectAll') }}
      selectionCheckboxProps={{ 'aria-label': t('clients.select') }}
      rowStyle={(client) => (client.is_archived ? { opacity: 0.6 } : undefined)}
      totalRecords={total}
      recordsPerPage={pageSize}
      page={page}
      onPageChange={onPageChange}
      sortStatus={{
        columnAccessor: order.replace(/^-/, ''),
        direction: order.startsWith('-') ? 'desc' : 'asc',
      }}
      onSortStatusChange={({ columnAccessor, direction }) => {
        const next = `${direction === 'desc' ? '-' : ''}${String(columnAccessor)}`
        const known = CLIENT_ORDERS.find((item) => item === next)
        if (known) onOrderChange(known)
      }}
      paginationText={({ from, to, totalRecords }) =>
        t('clients.pagination', { from, to, count: totalRecords })
      }
      columns={[
        {
          accessor: 'name',
          sortable: true,
          title: t('clients.columns.name'),
          render: (client) => (
            <Stack gap={2}>
              <Group gap="xs">
                <Text size="sm" fw={600}>
                  {clientName(client)}
                </Text>
                <ArchivedBadge client={client} />
              </Group>
              {Boolean(client.tags?.length) && (
                <Group gap={4}>
                  <ClientTags ids={client.tags ?? []} tags={tags} size="sm" />
                </Group>
              )}
              <Alert client={client} />
            </Stack>
          ),
        },
        {
          accessor: 'phone',
          title: t('clients.columns.phone'),
          render: (client) => <Phone client={client} />,
        },
        {
          accessor: 'visit_count',
          title: t('clients.columns.visits'),
          textAlign: 'right',
          visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.md})`,
          render: (client) => client.visit_count,
        },
        {
          accessor: 'last_visit_at',
          sortable: true,
          title: t('clients.columns.lastVisit'),
          noWrap: true,
          visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.md})`,
          render: (client) => (client.last_visit_at ? formatDate(client.last_visit_at) : '–'),
        },
        {
          accessor: 'next_visit_at',
          sortable: true,
          title: t('clients.columns.nextVisit'),
          noWrap: true,
          visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.md})`,
          render: (client) => (client.next_visit_at ? formatDateTime(client.next_visit_at) : '–'),
        },
        {
          accessor: 'actions',
          title: <VisuallyHidden>{t('clients.columns.actions')}</VisuallyHidden>,
          textAlign: 'right',
          render: (client) => <RowMenu client={client} canManage={canManage} actions={actions} />,
        },
      ]}
    />
  )
}

function ClientCards(props: Props) {
  const { clients, tags, fetching, empty, actions, page, total, pageSize, onPageChange } = props
  const { t } = useTranslation()

  if (clients.length === 0) {
    return (
      <Text c="dimmed" ta="center" py="xl">
        {fetching ? <Loader size="sm" /> : empty}
      </Text>
    )
  }
  const pages = Math.ceil(total / pageSize)
  return (
    <>
      {clients.map((client) => (
        <UnstyledButton key={client.id} onClick={() => actions.open(client)}>
          <Paper withBorder p="sm" style={client.is_archived ? { opacity: 0.6 } : undefined}>
            <Stack gap={4}>
              <Group justify="space-between" wrap="nowrap">
                <Text fw={600} truncate>
                  {clientName(client)}
                </Text>
                <ArchivedBadge client={client} />
              </Group>
              <Group justify="space-between" wrap="nowrap">
                <Phone client={client} />
                <Text size="xs" c="dimmed" style={{ flex: 'none' }}>
                  {t('visit.clientVisits', { count: client.visit_count })}
                </Text>
              </Group>
              <Alert client={client} />
              {Boolean(client.tags?.length) && (
                <Group gap={4}>
                  <ClientTags ids={client.tags ?? []} tags={tags} size="sm" />
                </Group>
              )}
            </Stack>
          </Paper>
        </UnstyledButton>
      ))}
      {pages > 1 && (
        <Group justify="center">
          <Pagination
            total={pages}
            value={page}
            onChange={onPageChange}
            size="sm"
            getControlProps={(control) => ({
              'aria-label': t(`clients.pageControls.${control}`),
            })}
          />
        </Group>
      )}
    </>
  )
}
