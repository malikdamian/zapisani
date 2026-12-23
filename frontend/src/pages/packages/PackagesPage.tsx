import {
  Badge,
  Box,
  Chip,
  Drawer,
  Group,
  Loader,
  Paper,
  Stack,
  Text,
  TextInput,
  UnstyledButton,
} from '@mantine/core'
import { useDebouncedValue, useMediaQuery } from '@mantine/hooks'
import { IconSearch } from '@tabler/icons-react'
import { DataTable } from 'mantine-datatable'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useSearchParams } from 'react-router'

import type { Package, PackagesListStatus } from '../../api/generated/model'
import { usePackagesList } from '../../api/generated/packages/packages'
import { useCurrentUser } from '../../auth/useMe'
import { MainAction } from '../../components/MainAction'
import { formatDay, formatPrice } from '../../lib/format'
import { endsSoon, todayInApp } from '../vouchers/vouchers'
import { PackageDetails } from './PackageDetails'
import { PackageDots } from './PackageDots'
import { PACKAGE_STATUS_COLOR, sellsPackages } from './packages'

type Filter = Exclude<PackagesListStatus, 'all'>

const FILTERS: readonly Filter[] = ['active', 'ending', 'owed', 'finished']

/** Vouchery i karnety › Karnety (PKG-3, mockup "Karnety"): who has how many treatments left. */
export function PackagesPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const navigate = useNavigate()
  const wide = useMediaQuery('(min-width: 75em)')
  const isPhone = useMediaQuery('(max-width: 47.99em)')
  // In the address, so a karnet just sold opens in the list.
  const [params, setParams] = useSearchParams()
  const selected = Number(params.get('id')) || null
  const select = (id: number | null) =>
    setParams(id === null ? {} : { id: String(id) }, { replace: true })
  const [status, setStatus] = useState<Filter>('active')
  const [search, setSearch] = useState('')
  const [query] = useDebouncedValue(search.trim(), 250)
  const packages = usePackagesList({ status, q: query || undefined })
  const rows = packages.data ?? []
  const details = selected !== null && (
    <PackageDetails key={selected} id={selected} onClose={() => select(null)} />
  )

  return (
    <Stack>
      <Group justify="space-between" gap="sm">
        <Group gap="sm">
          <TextInput
            aria-label={t('packages.search')}
            placeholder={t('packages.search')}
            leftSection={<IconSearch size={16} />}
            value={search}
            onChange={(event) => setSearch(event.currentTarget.value)}
            w={{ base: '100%', sm: 280 }}
          />
          <Chip.Group value={status} onChange={(value) => setStatus(value as Filter)}>
            <Group gap="xs" role="group" aria-label={t('packages.filter')}>
              {FILTERS.map((value) => (
                <Chip key={value} value={value}>
                  {t(`packages.filters.${value}`)}
                </Chip>
              ))}
            </Group>
          </Chip.Group>
        </Group>
        {sellsPackages(me) && (
          <MainAction onClick={() => void navigate('/vouchers/packages/sell')}>
            {t('packages.sell.title')}
          </MainAction>
        )}
      </Group>

      <Group align="flex-start" gap="md" wrap="nowrap">
        <Box visibleFrom="sm" style={{ flex: 1, minWidth: 0 }}>
          <DataTable<Package>
            records={rows}
            fetching={packages.isPending}
            minHeight={rows.length ? undefined : 160}
            noRecordsText={t('packages.empty')}
            withTableBorder
            borderRadius="md"
            highlightOnHover
            verticalSpacing="sm"
            onRowClick={({ record }) => select(record.id)}
            rowStyle={(record) =>
              record.id === selected
                ? { backgroundColor: 'var(--mantine-color-brand-0)' }
                : undefined
            }
            columns={[
              {
                accessor: 'client_name',
                title: t('packages.columns.client'),
                render: (record) => (
                  <Text size="sm" fw={600}>
                    {record.client_name}
                  </Text>
                ),
              },
              {
                accessor: 'name',
                title: t('packages.columns.package'),
                render: (record) => <PackageName item={record} />,
              },
              {
                accessor: 'left',
                title: t('packages.columns.left'),
                render: (record) => <TreatmentsLeft item={record} />,
              },
              {
                accessor: 'valid_until',
                title: t('packages.columns.validUntil'),
                render: (record) => (
                  <>
                    <ValidUntil item={record} />
                    <Owed item={record} />
                  </>
                ),
              },
            ]}
          />
        </Box>
        <Stack hiddenFrom="sm" gap="xs" style={{ flex: 1, minWidth: 0 }}>
          {rows.length === 0 && (
            <Text c="dimmed" ta="center" py="xl">
              {packages.isPending ? <Loader size="sm" /> : t('packages.empty')}
            </Text>
          )}
          {rows.map((item) => (
            <UnstyledButton key={item.id} onClick={() => select(item.id)}>
              <Paper withBorder p="sm">
                <Stack gap={6}>
                  <div>
                    <Text fw={600}>{item.client_name}</Text>
                    <PackageName item={item} />
                  </div>
                  <Group justify="space-between" align="flex-end" gap="xs">
                    <TreatmentsLeft item={item} />
                    <Box ta="right">
                      <Text size="xs" c="dimmed">
                        {t('packages.columns.validUntil')}
                      </Text>
                      <ValidUntil item={item} />
                    </Box>
                  </Group>
                  <Owed item={item} />
                </Stack>
              </Paper>
            </UnstyledButton>
          ))}
        </Stack>
        {wide && details && (
          <Paper withBorder p="md" radius="md" w={380} style={{ flexShrink: 0 }}>
            {details}
          </Paper>
        )}
      </Group>
      {!wide && (
        <Drawer
          opened={selected !== null}
          onClose={() => select(null)}
          position="right"
          withCloseButton={false}
          size={isPhone ? '100%' : 'md'}
        >
          {details}
        </Drawer>
      )}
    </Stack>
  )
}

function PackageName({ item }: { item: Package }) {
  const { t } = useTranslation()
  return (
    <Text size="sm">
      {t('packages.nameWithCount', {
        name: item.name,
        treatments: t('packages.treatments', { count: item.treatments }),
      })}
    </Text>
  )
}

function TreatmentsLeft({ item }: { item: Package }) {
  const { t } = useTranslation()
  return (
    <Stack gap={5}>
      <Group gap="xs">
        <Text size="sm">{t('packages.left', { left: item.left, count: item.treatments })}</Text>
        {item.status !== 'active' && (
          <Badge color={PACKAGE_STATUS_COLOR[item.status]} variant="light" miw="max-content">
            {t(`packages.status.${item.status}`)}
          </Badge>
        )}
      </Group>
      <PackageDots treatments={item.treatments} left={item.left} />
    </Stack>
  )
}

function ValidUntil({ item }: { item: Package }) {
  const soon = item.status === 'active' && endsSoon(item.valid_until, todayInApp())
  return (
    <Text size="sm" c={soon ? 'red.8' : undefined}>
      {formatDay(item.valid_until)}
    </Text>
  )
}

function Owed({ item }: { item: Package }) {
  const { t } = useTranslation()
  // Nobody pays for a karnet that was ended.
  if (item.status === 'ended' || Number(item.owed) === 0) return null
  return (
    <Text size="sm" fw={600} c="orange.9">
      {t('packages.owed', { amount: formatPrice(item.owed) })}
    </Text>
  )
}
