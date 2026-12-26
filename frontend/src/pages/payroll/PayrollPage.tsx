import {
  ActionIcon,
  Alert,
  Anchor,
  Badge,
  Box,
  Button,
  Drawer,
  Group,
  List,
  Modal,
  Paper,
  Stack,
  Text,
  Title,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconChevronLeft, IconChevronRight, IconPencil } from '@tabler/icons-react'
import { keepPreviousData, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { DataTable } from 'mantine-datatable'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import type { PayrollEntry } from '../../api/generated/model'
import {
  usePayrollMonthsApproveCreate,
  usePayrollMonthsForMonthRetrieve,
  usePayrollMonthsReopenCreate,
} from '../../api/generated/payroll/payroll'
import { useCurrentUser } from '../../auth/useMe'
import { formatDate, formatMoney, formatMonth } from '../../lib/format'
import { today } from '../finance/recurring/schedule'
import { ContractLabel, EntryDetails } from './EntryDetails'

/** Wynagrodzenia (PAY-2, mockup "Wynagrodzenia"): everyone's pay for a month, approved into
 * Finance's staff costs. */
export function PayrollPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const queryClient = useQueryClient()
  const wide = useMediaQuery('(min-width: 75em)')
  // Pay is usually settled after the month ends, so the page opens on the month before.
  const [month, setMonth] = useState(() =>
    dayjs(today()).subtract(1, 'month').startOf('month').format('YYYY-MM-DD'),
  )
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [confirming, setConfirming] = useState(false)
  const payroll = usePayrollMonthsForMonthRetrieve(
    { month },
    { query: { placeholderData: keepPreviousData } },
  )
  const refresh = () =>
    queryClient.invalidateQueries({
      predicate: (query) => {
        const key = String(query.queryKey[0])
        return key.startsWith('/api/payroll/') || key.startsWith('/api/finance/')
      },
    })
  const approve = usePayrollMonthsApproveCreate({
    mutation: {
      onSuccess: () => {
        setConfirming(false)
        notifications.show({ color: 'green', message: t('payroll.month.approvedMessage') })
        void refresh()
      },
    },
  })
  const reopen = usePayrollMonthsReopenCreate({
    mutation: {
      onSuccess: () => {
        notifications.show({ color: 'green', message: t('payroll.month.reopened') })
        void refresh()
      },
    },
  })

  const canManage = me.permissions.includes('manage_finance')
  const data = payroll.data
  const draft = data?.status === 'draft'
  const entries = data?.entries ?? []
  const selected = entries.find((entry) => entry.id === selectedId)
  const openVisits = data?.open_visits ?? []
  const shift = (months: number) => {
    setSelectedId(null)
    setMonth(dayjs(month).add(months, 'month').format('YYYY-MM-DD'))
  }
  const costsToReplace = data?.costs_to_replace ?? []
  const approveMonth = () =>
    data && approve.mutate({ id: data.id, data: { replace_costs: costsToReplace.length > 0 } })
  const monthName = formatMonth(month.slice(0, 7))
  const monthRuns = today() <= dayjs(month).endOf('month').format('YYYY-MM-DD')
  const details = selected && (
    <EntryDetails
      entry={selected}
      canCorrect={canManage && draft}
      onClose={() => setSelectedId(null)}
    />
  )
  const amount = (value: string, corrected = false) => (
    <Group gap={4} justify="flex-end" wrap="nowrap">
      {corrected && (
        <IconPencil
          size={14}
          color="var(--mantine-color-orange-8)"
          role="img"
          aria-label={t('payroll.month.corrected')}
        />
      )}
      <Text size="sm" c={corrected ? 'orange.8' : undefined} style={{ whiteSpace: 'nowrap' }}>
        {formatMoney(value)}
      </Text>
    </Group>
  )
  const total = (value: string | undefined) => (
    <Text size="sm" fw={700} ta="right" style={{ whiteSpace: 'nowrap' }}>
      {value === undefined ? '' : formatMoney(value)}
    </Text>
  )
  const totals = data?.totals

  return (
    <Stack>
      <Group justify="space-between" wrap="wrap">
        <Group gap="sm">
          <Title order={1} size="h2">
            {t('modules.payroll')}
          </Title>
          <Group gap={4}>
            <ActionIcon
              variant="subtle"
              aria-label={t('payroll.month.previous')}
              onClick={() => shift(-1)}
            >
              <IconChevronLeft size={16} />
            </ActionIcon>
            <Text fw={600} tt="capitalize" miw={130} ta="center">
              {formatMonth(month.slice(0, 7))}
            </Text>
            <ActionIcon
              variant="subtle"
              aria-label={t('payroll.month.next')}
              onClick={() => shift(1)}
            >
              <IconChevronRight size={16} />
            </ActionIcon>
          </Group>
          {data && (
            <Badge color={draft ? 'yellow' : 'green'} variant="light">
              {draft
                ? t('payroll.month.draft')
                : t('payroll.month.approved', { date: formatDate(data.approved_at ?? '') })}
            </Badge>
          )}
        </Group>
        {canManage && data && (
          <Group gap="xs">
            {draft ? (
              <Button
                disabled={openVisits.length > 0 || entries.length === 0}
                onClick={() => setConfirming(true)}
              >
                {t('payroll.month.approve')}
              </Button>
            ) : (
              <Button
                variant="default"
                loading={reopen.isPending}
                onClick={() => reopen.mutate({ id: data.id })}
              >
                {t('payroll.month.reopen')}
              </Button>
            )}
          </Group>
        )}
      </Group>

      {draft && openVisits.length > 0 && (
        <Alert color="yellow">
          <Group justify="space-between" gap="sm">
            <Text size="sm">
              {t('payroll.month.openVisits', {
                count: openVisits.length,
                month: formatMonth(month.slice(0, 7)),
              })}
            </Text>
            <Anchor component={Link} to="/calendar/to-close" size="sm" fw={600}>
              {t('calendar.tabs.toClose', { count: openVisits.length })}
            </Anchor>
          </Group>
        </Alert>
      )}

      <Group align="flex-start" gap="md" wrap="nowrap">
        <Box style={{ flex: 1, minWidth: 0 }}>
          {data && entries.length === 0 ? (
            // The table is wider than a phone and would cut the text off.
            <Paper withBorder p="xl" radius="md">
              <Text size="sm" c="dimmed" ta="center">
                {t('payroll.month.empty')}
              </Text>
            </Paper>
          ) : (
            <DataTable<PayrollEntry>
              records={entries}
              fetching={payroll.isPending}
              minHeight={entries.length ? undefined : 160}
              noRecordsText=""
              withTableBorder
              borderRadius="md"
              highlightOnHover
              verticalSpacing="sm"
              onRowClick={({ record }) => setSelectedId(record.id)}
              rowStyle={(record) =>
                record.id === selectedId
                  ? { backgroundColor: 'var(--mantine-color-teal-0)' }
                  : undefined
              }
              columns={[
                {
                  accessor: 'staff_member_name',
                  title: t('payroll.month.columns.person'),
                  render: (entry) => (
                    <div>
                      <Text size="sm" fw={600}>
                        {entry.staff_member_name}
                      </Text>
                      <Text size="xs" c="dimmed">
                        <ContractLabel entry={entry} />
                      </Text>
                    </div>
                  ),
                  footer: (
                    <Text size="sm" fw={700}>
                      {t('payroll.month.total')}
                    </Text>
                  ),
                },
                {
                  accessor: 'services_count',
                  title: t('payroll.month.columns.services'),
                  visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.md})`,
                  render: (entry) => (
                    <Text size="sm" style={{ whiteSpace: 'nowrap' }}>
                      {entry.services_count} · {formatMoney(entry.services_value)}
                    </Text>
                  ),
                  footer: (
                    <Text size="sm" fw={700}>
                      {totals?.services_count ?? ''}
                    </Text>
                  ),
                },
                ...(
                  [
                    ['base_salary', 'sm'],
                    ['commission', 'sm'],
                    ['gross', 'md'],
                  ] as const
                ).map(([field, breakpoint]) => ({
                  accessor: field,
                  title: t(`payroll.month.columns.${field}`),
                  textAlign: 'right' as const,
                  visibleMediaQuery: (theme: { breakpoints: Record<string, string> }) =>
                    `(min-width: ${theme.breakpoints[breakpoint]})`,
                  render: (entry: PayrollEntry) => amount(entry[field]),
                  footer: total(totals?.[field]),
                })),
                ...(['zus', 'tax', 'net'] as const).map((field) => ({
                  accessor: field,
                  title: t(`payroll.month.columns.${field}`),
                  textAlign: 'right' as const,
                  render: (entry: PayrollEntry) =>
                    amount(entry[field], entry[`${field}_correction`] != null),
                  footer: total(totals?.[field]),
                })),
                {
                  accessor: 'cost',
                  title: t('payroll.month.columns.cost'),
                  textAlign: 'right',
                  render: (entry) => (
                    <Text size="sm" fw={700} ta="right" style={{ whiteSpace: 'nowrap' }}>
                      {formatMoney(entry.cost)}
                    </Text>
                  ),
                  footer: total(totals?.cost),
                },
              ]}
            />
          )}
          <Text size="xs" c="dimmed" mt="xs">
            {t('payroll.month.note')}
          </Text>
        </Box>
        {wide && details && (
          <Paper withBorder p="md" radius="md" w={380} style={{ flexShrink: 0 }}>
            {details}
          </Paper>
        )}
      </Group>
      {!wide && (
        <Drawer
          opened={selected !== undefined}
          onClose={() => setSelectedId(null)}
          position="right"
          withCloseButton={false}
          size="md"
        >
          {details}
        </Drawer>
      )}

      <Modal
        opened={confirming}
        onClose={() => setConfirming(false)}
        title={t('payroll.month.confirmTitle', { month: monthName })}
      >
        <Stack gap="sm">
          <Text size="sm">
            {t('payroll.month.confirmText', { cost: formatMoney(totals?.cost ?? '0') })}
          </Text>
          {monthRuns && <Alert color="orange">{t('payroll.month.confirmEarly')}</Alert>}
          {costsToReplace.length > 0 && (
            <Alert color="orange">
              <Text size="sm">{t('payroll.month.replaceText')}</Text>
              <List size="sm">
                {costsToReplace.map((name) => (
                  <List.Item key={name}>{name}</List.Item>
                ))}
              </List>
            </Alert>
          )}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setConfirming(false)}>
              {t('common.cancel')}
            </Button>
            <Button loading={approve.isPending} onClick={approveMonth}>
              {t(
                costsToReplace.length > 0
                  ? 'payroll.month.replaceConfirm'
                  : 'payroll.month.confirm',
              )}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
