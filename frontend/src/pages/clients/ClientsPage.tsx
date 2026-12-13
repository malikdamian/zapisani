import { Alert, Button, Group, Stack, Text, Title } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconCopy, IconDownload, IconUpload } from '@tabler/icons-react'
import { keepPreviousData } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useSearchParams } from 'react-router'

import { useDownload } from '../../api/download'
import {
  getClientsExportRetrieveUrl,
  useClientsBulkCreate,
  useClientsDuplicatesList,
  useClientsHistoryList,
  useClientsList,
  useClientsPartialUpdate,
  useClientsTagsList,
} from '../../api/generated/clients/clients'
import type { Client, ClientBulkActionEnum } from '../../api/generated/model'
import { useCurrentUser } from '../../auth/useMe'
import { HistoryDrawer } from '../../components/HistoryDrawer'
import { MainAction } from '../../components/MainAction'
import { ClientBulkBar } from './ClientBulkBar'
import { ClientFiltersBar } from './ClientFiltersBar'
import { type ClientActions, ClientList } from './ClientList'
import { ClientModal } from './ClientModal'
import {
  apiParams,
  type ClientFilters,
  clientName,
  exportParams,
  filtersToSearchParams,
  PAGE_SIZE,
  parseFilters,
} from './clients'
import { useRefreshClients } from './queries'

type Dialog = { kind: 'client'; client?: Client } | { kind: 'history'; client: Client }

/** Klienci: everyone in the salon sees the clients; manage_clients adds and changes them. */
export function ClientsPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const canManage = me.permissions.includes('manage_clients')
  const canExport = me.permissions.includes('export_data')
  const canImport = me.permissions.includes('manage_settings')
  const [searchParams, setSearchParams] = useSearchParams()
  const filters = parseFilters(searchParams)
  const params = apiParams(filters)
  const clients = useClientsList(params, { query: { placeholderData: keepPreviousData } })
  const tags = useClientsTagsList()
  const duplicates = useClientsDuplicatesList()
  const tagsById = useMemo(
    () => new Map((tags.data ?? []).map((tag) => [tag.id, tag])),
    [tags.data],
  )
  const refresh = useRefreshClients()
  const navigate = useNavigate()
  const download = useDownload()
  const [selected, setSelected] = useState<Client[]>([])
  // The dialog stays set while it closes, so its content does not vanish mid-animation.
  const [dialog, setDialog] = useState<Dialog>()
  const [dialogOpened, dialogState] = useDisclosure()
  const history = useClientsHistoryList(dialog?.client?.id ?? 0, {
    query: { enabled: dialog?.kind === 'history' && dialogOpened },
  })

  const changeFilters = (next: ClientFilters) => {
    setSelected([])
    setSearchParams(filtersToSearchParams(next), { replace: true })
  }
  const open = (next: Dialog) => {
    setDialog(next)
    dialogState.open()
  }
  const archive = useClientsPartialUpdate({
    mutation: {
      onSuccess: (client) => {
        const key = client.is_archived ? 'archived' : 'restored'
        notifications.show({
          color: 'green',
          message: t(`clients.notifications.${key}`, { name: clientName(client) }),
        })
        void refresh()
      },
    },
  })
  const bulk = useClientsBulkCreate({
    mutation: {
      onSuccess: (_, { data }) => {
        notifications.show({
          color: 'green',
          message: t('clients.bulk.done', { count: data.ids.length }),
        })
        setSelected([])
        void refresh()
      },
    },
  })

  const actions: ClientActions = {
    open: (client) => void navigate(`/clients/${client.id}`),
    edit: (client) => open({ kind: 'client', client }),
    showHistory: (client) => open({ kind: 'history', client }),
    setArchived: (client, archived) =>
      archive.mutate({ id: client.id, data: { is_archived: archived } }),
  }
  const runBulk = (action: ClientBulkActionEnum, tag?: number) =>
    bulk.mutate({ data: { ids: selected.map((client) => client.id), action, tag } })
  const total = clients.data?.count ?? 0
  const tagNames = filters.tags
    .map((id) => tagsById.get(id)?.name)
    .filter((name): name is string => Boolean(name))
  const empty = filters.search ? t('clients.notFound') : t('clients.empty')

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={1} size="h2">
          {t('modules.clients')}
        </Title>
        <Group gap="xs">
          <Button
            component={Link}
            to="/clients/duplicates"
            variant="default"
            leftSection={<IconCopy size={16} />}
          >
            {t('clients.duplicates.button', { count: duplicates.data?.length ?? 0 })}
          </Button>
          {canImport && (
            <Button
              component={Link}
              to="/settings/import"
              variant="default"
              leftSection={<IconUpload size={16} />}
            >
              {t('clients.importButton')}
            </Button>
          )}
          {canExport && (
            <Button
              variant="default"
              leftSection={<IconDownload size={16} />}
              loading={download.isPending && selected.length === 0}
              disabled={total === 0}
              onClick={() => download.mutate(getClientsExportRetrieveUrl(exportParams(filters)))}
            >
              {t('clients.export')}
            </Button>
          )}
          {canManage && (
            <MainAction onClick={() => open({ kind: 'client' })}>{t('clients.add')}</MainAction>
          )}
        </Group>
      </Group>

      <ClientFiltersBar filters={filters} tags={tags.data ?? []} onChange={changeFilters} />

      {clients.data && (
        <Text size="sm" c="dimmed">
          <ResultCount total={total} tagNames={tagNames} />
        </Text>
      )}

      {selected.length > 0 && (
        <ClientBulkBar
          selected={selected}
          tags={tags.data ?? []}
          canManage={canManage}
          canExport={canExport}
          pending={bulk.isPending}
          exporting={download.isPending}
          onAction={runBulk}
          onExport={() =>
            download.mutate(
              getClientsExportRetrieveUrl({ ids: selected.map((client) => client.id) }),
            )
          }
          onClear={() => setSelected([])}
        />
      )}

      {clients.isError ? (
        <Alert color="red">
          <Group justify="space-between">
            {t('clients.loadFailed')}
            <Button variant="white" color="red" size="xs" onClick={() => void clients.refetch()}>
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      ) : (
        <ClientList
          clients={clients.data?.results ?? []}
          tags={tagsById}
          fetching={clients.isFetching}
          canManage={canManage}
          selection={canManage || canExport ? { selected, onChange: setSelected } : undefined}
          page={filters.page}
          total={total}
          pageSize={PAGE_SIZE}
          onPageChange={(page) => setSearchParams(filtersToSearchParams({ ...filters, page }))}
          order={filters.order}
          onOrderChange={(order) =>
            setSearchParams(filtersToSearchParams({ ...filters, order, page: 1 }))
          }
          empty={empty}
          actions={actions}
        />
      )}

      <Text size="xs" c="dimmed">
        {t('clients.searchHint')}
      </Text>

      <ClientModal
        opened={dialogOpened && dialog?.kind === 'client'}
        client={dialog?.kind === 'client' ? dialog.client : undefined}
        tags={tags.data ?? []}
        readOnly={!canManage}
        onClose={dialogState.close}
        onOpenClient={(client) => {
          dialogState.close()
          void navigate(`/clients/${client.id}`)
        }}
      />
      <HistoryDrawer
        opened={dialogOpened && dialog?.kind === 'history'}
        onClose={dialogState.close}
        subject={dialog?.client && clientName(dialog.client)}
        history={history}
      />
    </Stack>
  )
}

/** "61 klientek", or "3 z tagiem VIP" when tags are chosen (UI review C3). */
function ResultCount({ total, tagNames }: { total: number; tagNames: string[] }) {
  const { t } = useTranslation()
  if (tagNames.length === 0) return <>{t('clients.count', { count: total })}</>
  const tags = tagNames.join(', ')
  return (
    <>
      {tagNames.length === 1
        ? t('clients.countTag', { number: total, tags })
        : t('clients.countTags', { number: total, tags })}
    </>
  )
}
