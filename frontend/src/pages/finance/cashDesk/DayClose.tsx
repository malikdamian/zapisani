import { Button, Group, Paper, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconLock, IconLockOpen } from '@tabler/icons-react'
import { DataTable } from 'mantine-datatable'
import { useTranslation } from 'react-i18next'

import {
  useFinanceCashDeskClosesList,
  useFinanceCashDeskClosesReopenCreate,
} from '../../../api/generated/finance/finance'
import type { CashDayClose } from '../../../api/generated/model'
import { formatDayOfMonth, formatMoney, formatMonth, formatTime } from '../../../lib/format'
import { apiCents, differenceColor, monthOf } from './cashDesk'
import { Figure } from './Figure'
import { useRefreshCashDesk } from './queries'

/** What was counted when the day was closed; ``canReopen`` lets the day be changed again. */
export function ClosedDay({ close, canReopen }: { close: CashDayClose; canReopen: boolean }) {
  const { t } = useTranslation()
  const refresh = useRefreshCashDesk()
  const reopen = useFinanceCashDeskClosesReopenCreate({
    mutation: {
      onSuccess: () => {
        notifications.show({ color: 'green', message: t('finance.cashDesk.close.reopened') })
        void refresh()
      },
    },
  })
  const time = formatTime(close.created_at)
  const difference = apiCents(close.difference)

  return (
    <Paper withBorder radius="md" p="md">
      <Stack gap="sm">
        <Group justify="space-between">
          <Group gap="xs">
            <IconLock size={16} />
            <Text fw={600}>{t('finance.cashDesk.close.closedTitle')}</Text>
            <Text size="sm" c="dimmed">
              {close.staff_member_name
                ? t('finance.cashDesk.close.closedAtBy', { time, name: close.staff_member_name })
                : t('finance.cashDesk.close.closedAt', { time })}
            </Text>
          </Group>
          {canReopen && (
            <Button
              variant="default"
              size="xs"
              leftSection={<IconLockOpen size={16} />}
              loading={reopen.isPending}
              onClick={() => reopen.mutate({ id: close.id })}
            >
              {t('finance.cashDesk.close.reopen')}
            </Button>
          )}
        </Group>
        <SimpleGrid cols={{ base: 2, xs: 3, md: 6 }} spacing="sm">
          <Figure
            label={t('finance.cashDesk.close.opening')}
            value={formatMoney(close.opening_cash ?? '0')}
          />
          <Figure
            label={t('finance.cashDesk.close.expectedCash')}
            value={formatMoney(close.expected_cash)}
          />
          <Figure
            label={t('finance.cashDesk.close.counted')}
            value={formatMoney(close.counted_cash)}
          />
          <Figure
            label={t('finance.cashDesk.close.difference')}
            value={formatMoney(close.difference, { signed: true })}
            color={differenceColor(difference)}
          />
          <Figure label={t('finance.cashDesk.close.left')} value={formatMoney(close.left_cash)} />
          <Figure
            label={t('finance.cashDesk.close.takenOut')}
            value={formatMoney(close.taken_out)}
          />
        </SimpleGrid>
        {close.note && (
          <Text size="sm" style={{ whiteSpace: 'pre-line' }}>
            {close.note}
          </Text>
        )}
      </Stack>
    </Paper>
  )
}

/** The closes of the month of ``day``; a row opens its day. */
export function ClosesHistory({ day, onPick }: { day: string; onPick: (day: string) => void }) {
  const { t } = useTranslation()
  const closes = useFinanceCashDeskClosesList({ ...monthOf(day), is_archived: false })
  const records = closes.data ?? []
  const money = (amount: string) => (
    <Text size="sm" style={{ whiteSpace: 'nowrap' }}>
      {formatMoney(amount)}
    </Text>
  )

  return (
    <Stack gap="xs">
      <Title order={4} fz="md">
        {t('finance.cashDesk.history.title', { month: formatMonth(day.slice(0, 7)) })}
      </Title>
      <DataTable<CashDayClose>
        records={records}
        fetching={closes.isFetching}
        minHeight={records.length ? undefined : 120}
        noRecordsText={t('finance.cashDesk.history.empty')}
        withTableBorder
        borderRadius="md"
        highlightOnHover
        onRowClick={({ record }) => record.date && onPick(record.date)}
        columns={[
          {
            accessor: 'date',
            title: t('finance.cashDesk.history.day'),
            render: (close) => (close.date ? formatDayOfMonth(close.date) : ''),
          },
          {
            accessor: 'staff_member_name',
            title: t('finance.cashDesk.history.closedBy'),
            visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.sm})`,
            render: (close) => close.staff_member_name ?? '',
          },
          {
            accessor: 'expected_cash',
            title: t('finance.cashDesk.close.expectedCash'),
            textAlign: 'right',
            visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.lg})`,
            render: (close) => money(close.expected_cash),
          },
          {
            accessor: 'counted_cash',
            title: t('finance.cashDesk.close.counted'),
            textAlign: 'right',
            visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.sm})`,
            render: (close) => money(close.counted_cash),
          },
          {
            accessor: 'difference',
            title: t('finance.cashDesk.close.difference'),
            textAlign: 'right',
            render: (close) => (
              <Text
                size="sm"
                fw={600}
                c={differenceColor(apiCents(close.difference))}
                style={{ whiteSpace: 'nowrap' }}
              >
                {formatMoney(close.difference, { signed: true })}
              </Text>
            ),
          },
          {
            accessor: 'taken_out',
            title: t('finance.cashDesk.close.takenOut'),
            textAlign: 'right',
            visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.sm})`,
            render: (close) => money(close.taken_out),
          },
          {
            accessor: 'left_cash',
            title: t('finance.cashDesk.close.left'),
            textAlign: 'right',
            render: (close) => money(close.left_cash),
          },
        ]}
      />
    </Stack>
  )
}
