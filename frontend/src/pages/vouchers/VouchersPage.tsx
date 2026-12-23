import {
  Badge,
  Box,
  Button,
  Drawer,
  Group,
  Paper,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useDebouncedValue, useMediaQuery } from '@mantine/hooks'
import { IconSearch } from '@tabler/icons-react'
import { DataTable } from 'mantine-datatable'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { Voucher, VouchersListStatus } from '../../api/generated/model'
import { useVouchersList, useVouchersSummaryRetrieve } from '../../api/generated/vouchers/vouchers'
import { useCurrentUser } from '../../auth/useMe'
import { MainAction } from '../../components/MainAction'
import { formatDay, formatMoney } from '../../lib/format'
import { PaperVoucherModal } from './PaperVoucherModal'
import { SellVoucherModal } from './SellVoucherModal'
import { VoucherDetails } from './VoucherDetails'
import { endsSoon, formatCode, STATUS_COLOR, todayInApp } from './vouchers'

const FILTERS: readonly VouchersListStatus[] = ['active', 'used', 'expired', 'all']

/** Vouchery (VCH-1, mockup "Vouchery"): totals, the list, details, selling and paper ones. */
export function VouchersPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const wide = useMediaQuery('(min-width: 75em)')
  const isPhone = useMediaQuery('(max-width: 48em)')
  const [status, setStatus] = useState<VouchersListStatus>('active')
  const [search, setSearch] = useState('')
  const [query] = useDebouncedValue(search.trim(), 250)
  const [selected, setSelected] = useState<number | null>(null)
  const [selling, setSelling] = useState(false)
  const [addingPaper, setAddingPaper] = useState(false)
  const vouchers = useVouchersList({ status, q: query || undefined })
  const seesSums = me.permissions.includes('view_finance')
  const summary = useVouchersSummaryRetrieve(undefined, { query: { enabled: seesSums } })
  const canSell = me.permissions.includes('cash_desk') && me.permissions.includes('close_visits')
  const canManage = me.permissions.includes('manage_finance')
  const today = todayInApp()
  const rows = vouchers.data ?? []
  const details = selected !== null && (
    <VoucherDetails id={selected} canManage={canManage} onClose={() => setSelected(null)} />
  )

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={1} size="h2">
          {t('modules.vouchers')}
        </Title>
        <Group gap="xs">
          {canManage && (
            <Button variant="default" onClick={() => setAddingPaper(true)}>
              {t('vouchers.addPaper')}
            </Button>
          )}
          {canSell && (
            <MainAction onClick={() => setSelling(true)}>{t('vouchers.sell.button')}</MainAction>
          )}
        </Group>
      </Group>

      {seesSums && (
        <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="sm">
          <Stat
            label={t('vouchers.summary.sold')}
            value={summary.data ? formatMoney(summary.data.sold_total) : '–'}
            hint={t('vouchers.summary.soldHint', { count: summary.data?.sold_count ?? 0 })}
          />
          <Stat
            label={t('vouchers.summary.open')}
            value={summary.data ? formatMoney(summary.data.open_total) : '–'}
            hint={t('vouchers.summary.openHint')}
          />
          <Stat
            label={t('vouchers.summary.expiring')}
            value={String(summary.data?.expiring_count ?? '–')}
            hint={t('vouchers.summary.expiringHint', {
              amount: formatMoney(summary.data?.expiring_total ?? '0'),
            })}
            warn={Boolean(summary.data?.expiring_count)}
          />
        </SimpleGrid>
      )}

      <Group gap="sm" wrap="wrap">
        <TextInput
          aria-label={t('vouchers.search')}
          placeholder={t('vouchers.search')}
          leftSection={<IconSearch size={16} />}
          value={search}
          onChange={(event) => setSearch(event.currentTarget.value)}
          w={{ base: '100%', sm: 320 }}
        />
        <SegmentedControl
          size={isPhone ? 'xs' : 'sm'}
          value={status}
          onChange={(value) => setStatus(value as VouchersListStatus)}
          data={FILTERS.map((value) => ({ value, label: t(`vouchers.filters.${value}`) }))}
        />
      </Group>

      <Group align="flex-start" gap="md" wrap="nowrap">
        <Box style={{ flex: 1, minWidth: 0 }}>
          <DataTable<Voucher>
            records={rows}
            fetching={vouchers.isPending}
            minHeight={rows.length ? undefined : 160}
            noRecordsText={t('vouchers.empty')}
            withTableBorder
            borderRadius="md"
            highlightOnHover
            verticalSpacing="sm"
            onRowClick={({ record }) => setSelected(record.id)}
            rowStyle={(record) =>
              record.id === selected
                ? { backgroundColor: 'var(--mantine-color-teal-0)' }
                : undefined
            }
            columns={[
              {
                accessor: 'code',
                title: t('vouchers.columns.code'),
                render: (record) => (
                  <Text fw={700} size="sm" style={{ letterSpacing: 1, whiteSpace: 'nowrap' }}>
                    {formatCode(record.code)}
                  </Text>
                ),
              },
              {
                accessor: 'recipient_name',
                title: t('vouchers.columns.recipient'),
                render: (record) => (
                  <Text size="sm" fw={600}>
                    {record.recipient_name || '–'}
                  </Text>
                ),
              },
              {
                accessor: 'kind',
                title: t('vouchers.columns.kind'),
                visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.sm})`,
                render: (record) =>
                  record.kind === 'amount'
                    ? t('vouchers.kindAmount', { value: formatMoney(record.value) })
                    : t('vouchers.kindService', { service: record.service_name ?? '' }),
              },
              {
                accessor: 'balance',
                title: t('vouchers.columns.balance'),
                textAlign: 'right',
                render: (record) => (
                  <Text size="sm" fw={600}>
                    {formatMoney(record.balance)}
                  </Text>
                ),
              },
              {
                accessor: 'valid_until',
                title: t('vouchers.columns.validUntil'),
                visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.sm})`,
                render: (record) => (
                  <Text
                    size="sm"
                    c={
                      record.status === 'active' && endsSoon(record.valid_until, today)
                        ? 'orange.8'
                        : undefined
                    }
                  >
                    {formatDay(record.valid_until)}
                  </Text>
                ),
              },
              {
                accessor: 'buyer_name',
                title: t('vouchers.columns.buyer'),
                visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.md})`,
                render: (record) => record.buyer_name ?? '–',
              },
              {
                accessor: 'status',
                title: t('vouchers.columns.status'),
                // On a phone the filter above says it already.
                visibleMediaQuery: (theme) =>
                  status === 'all' ? 'all' : `(min-width: ${theme.breakpoints.sm})`,
                render: (record) => (
                  <Badge miw="max-content" color={STATUS_COLOR[record.status]} variant="light">
                    {t(`vouchers.status.${record.status}`)}
                  </Badge>
                ),
              },
            ]}
          />
        </Box>
        {wide && details && (
          <Paper withBorder p="md" radius="md" w={360} style={{ flexShrink: 0 }}>
            {details}
          </Paper>
        )}
      </Group>
      {!wide && (
        <Drawer
          opened={selected !== null}
          onClose={() => setSelected(null)}
          position="right"
          withCloseButton={false}
          size="md"
        >
          {details}
        </Drawer>
      )}

      <SellVoucherModal opened={selling} onClose={() => setSelling(false)} />
      <PaperVoucherModal opened={addingPaper} onClose={() => setAddingPaper(false)} />
    </Stack>
  )
}

type StatProps = { label: string; value: string; hint: string; warn?: boolean }

function Stat({ label, value, hint, warn }: StatProps) {
  return (
    <Paper withBorder p="sm" radius="md">
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text fw={700} size="xl" c={warn ? 'orange.8' : undefined}>
        {value}
      </Text>
      <Text size="xs" c="dimmed">
        {hint}
      </Text>
    </Paper>
  )
}
