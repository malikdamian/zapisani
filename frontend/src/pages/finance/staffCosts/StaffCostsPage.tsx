import {
  ActionIcon,
  Alert,
  Badge,
  Box,
  Button,
  Card,
  Center,
  Group,
  Loader,
  Menu,
  Popover,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  VisuallyHidden,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { DataTable } from 'mantine-datatable'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import {
  getFinanceStaffCostsMonthRetrieveQueryKey,
  useFinanceStaffCostsCopyPreviousMonthCreate,
  useFinanceStaffCostsHistoryList,
  useFinanceStaffCostsMonthRetrieve,
} from '../../../api/generated/finance/finance'
import type { StaffCostPerson, StaffCostRow } from '../../../api/generated/model'
import { useCurrentUser } from '../../../auth/useMe'
import { HistoryDrawer } from '../../../components/HistoryDrawer'
import { formatMoney, formatMonth } from '../../../lib/format'
import { useFinancePeriod } from '../usePeriod'
import { AMOUNT_FIELDS, type AmountField, amountOf, hasNoAmounts } from './amounts'
import { AmountInput } from './AmountInput'
import { useSaveStaffCost } from './useSaveStaffCost'
import { MoreButton } from '../../../components/MoreButton'
import { IconInfoCircle } from '@tabler/icons-react'

const fullName = (person: StaffCostPerson) => `${person.first_name} ${person.last_name}`.trim()

export function StaffCostsPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const canEdit = me.permissions.includes('manage_finance')
  const month = useFinancePeriod('month')[0].start
  const [showInactive, setShowInactive] = useState(false)
  const costs = useFinanceStaffCostsMonthRetrieve({
    month,
    ...(showInactive && { include_inactive: true }),
  })
  const queryClient = useQueryClient()
  const save = useSaveStaffCost(month)
  // The row stays set while the drawer closes, so its content does not vanish mid-animation.
  const [historyRow, setHistoryRow] = useState<StaffCostRow>()
  const [historyOpened, historyState] = useDisclosure()
  const copy = useFinanceStaffCostsCopyPreviousMonthCreate({
    mutation: {
      onSuccess: ({ copied }) => {
        notifications.show({
          color: copied ? 'green' : 'blue',
          message: copied
            ? t('finance.staffCosts.copied', { count: copied })
            : t('finance.staffCosts.nothingToCopy'),
        })
        void queryClient.invalidateQueries({
          queryKey: getFinanceStaffCostsMonthRetrieveQueryKey(),
        })
      },
    },
  })

  const rows = costs.data?.rows ?? []
  const label = (field: AmountField | 'total') => t(`finance.staffCosts.columns.${field}`)
  const showHistory = (row: StaffCostRow) => {
    setHistoryRow(row)
    historyState.open()
  }
  const amount = (row: StaffCostRow, field: AmountField, withLabel = false) =>
    canEdit && !row.cost?.from_payroll ? (
      <AmountInput
        label={
          withLabel
            ? label(field)
            : t('finance.staffCosts.amountLabel', {
                field: label(field),
                name: fullName(row.staff_member),
              })
        }
        withLabel={withLabel}
        amount={amountOf(row.cost, field)}
        onSave={(value) => save(row, field, value)}
      />
    ) : (
      <Text size="sm" ta="right">
        {formatMoney(amountOf(row.cost, field))}
      </Text>
    )

  return (
    <Stack>
      <Group justify="space-between">
        <Group gap={4} wrap="nowrap">
          <Text c="dimmed">{t('finance.staffCosts.description')}</Text>
          <Popover width={320} withArrow shadow="md">
            <Popover.Target>
              <ActionIcon
                variant="subtle"
                color="gray"
                aria-label={t('finance.staffCosts.meaningLabel')}
              >
                <IconInfoCircle size={16} />
              </ActionIcon>
            </Popover.Target>
            <Popover.Dropdown>
              <Text size="sm">{t('finance.staffCosts.meaning')}</Text>
            </Popover.Dropdown>
          </Popover>
        </Group>
        <Group>
          <Switch
            label={t('finance.staffCosts.showInactive')}
            checked={showInactive}
            onChange={(event) => setShowInactive(event.currentTarget.checked)}
          />
          {canEdit && (
            <Button
              variant="default"
              loading={copy.isPending}
              onClick={() => copy.mutate({ data: { month } })}
            >
              {t('finance.staffCosts.copy')}
            </Button>
          )}
        </Group>
      </Group>

      {costs.isError ? (
        <Alert color="red">
          <Group justify="space-between">
            {t('finance.staffCosts.loadFailed')}
            <Button variant="white" color="red" size="xs" onClick={() => void costs.refetch()}>
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      ) : (
        // A new month starts with fresh cells, without drafts of the previous one.
        <Box key={month}>
          <Box visibleFrom="lg">
            <DataTable<StaffCostRow>
              records={rows}
              idAccessor={(row) => row.staff_member.id}
              fetching={costs.isPending}
              minHeight={rows.length ? undefined : 160}
              noRecordsText={t('finance.staffCosts.empty')}
              withTableBorder
              borderRadius="md"
              verticalSpacing="xs"
              columns={[
                {
                  accessor: 'person',
                  title: t('finance.staffCosts.columns.person'),
                  render: (row) => <PersonName row={row} />,
                  footer: t('finance.staffCosts.monthTotal'),
                },
                ...AMOUNT_FIELDS.map((field) => ({
                  accessor: field,
                  title: label(field),
                  textAlign: 'right' as const,
                  width: 130,
                  render: (row: StaffCostRow) => amount(row, field),
                  footer: costs.data && formatMoney(costs.data.totals[field]),
                })),
                {
                  accessor: 'total',
                  title: label('total'),
                  textAlign: 'right',
                  render: (row) => (
                    <Text size="sm" fw={600} style={{ whiteSpace: 'nowrap' }}>
                      {formatMoney(amountOf(row.cost, 'total'))}
                    </Text>
                  ),
                  footer: costs.data && (
                    <Text size="sm" fw={700} style={{ whiteSpace: 'nowrap' }}>
                      {formatMoney(costs.data.totals.total)}
                    </Text>
                  ),
                },
                {
                  accessor: 'actions',
                  title: <VisuallyHidden>{t('finance.staffCosts.columns.actions')}</VisuallyHidden>,
                  textAlign: 'right',
                  width: 50,
                  render: (row) => <RowMenu row={row} onHistory={showHistory} />,
                },
              ]}
            />
          </Box>

          <Stack hiddenFrom="lg" gap="sm">
            {costs.isPending && (
              <Center py="xl">
                <Loader />
              </Center>
            )}
            {costs.isSuccess && rows.length === 0 && (
              <Text c="dimmed">{t('finance.staffCosts.empty')}</Text>
            )}
            {rows.map((row) => (
              <Card key={row.staff_member.id} withBorder padding="sm" radius="md">
                <Group justify="space-between" wrap="nowrap" mb="xs">
                  <PersonName row={row} />
                  <Group gap="xs" wrap="nowrap">
                    <Text fw={600} style={{ whiteSpace: 'nowrap' }}>
                      {formatMoney(amountOf(row.cost, 'total'))}
                    </Text>
                    <RowMenu row={row} onHistory={showHistory} />
                  </Group>
                </Group>
                <SimpleGrid cols={{ base: 2, sm: 5 }} spacing="xs">
                  {AMOUNT_FIELDS.map((field) =>
                    canEdit ? (
                      <Box key={field}>{amount(row, field, true)}</Box>
                    ) : (
                      <Box key={field}>
                        <Text size="xs" c="dimmed">
                          {label(field)}
                        </Text>
                        <Text size="sm">{formatMoney(amountOf(row.cost, field))}</Text>
                      </Box>
                    ),
                  )}
                </SimpleGrid>
              </Card>
            ))}
            {costs.data && rows.length > 0 && (
              <Card withBorder padding="sm" radius="md">
                <Group justify="space-between">
                  <Text fw={600}>{t('finance.staffCosts.monthTotal')}</Text>
                  <Text fw={700}>{formatMoney(costs.data.totals.total)}</Text>
                </Group>
              </Card>
            )}
          </Stack>
        </Box>
      )}

      <StaffCostHistoryDrawer
        opened={historyOpened}
        row={historyRow}
        month={month}
        onClose={historyState.close}
      />
    </Stack>
  )
}

/** Greyed out when inactive or without amounts in the month, so the filled rows stand out. */
function PersonName({ row }: { row: StaffCostRow }) {
  const { t } = useTranslation()
  const person = row.staff_member
  const dimmed = !person.is_active || hasNoAmounts(row.cost)
  return (
    <Group gap={6}>
      <Text size="sm" fw={500} c={dimmed ? 'dimmed' : undefined}>
        {fullName(person)}
      </Text>
      {row.cost?.from_payroll && (
        <Badge variant="light" color="teal" size="sm">
          {t('finance.staffCosts.fromPayroll')}
        </Badge>
      )}
      {!person.is_active && (
        <Badge variant="light" color="gray" size="sm">
          {t('finance.staffCosts.inactive')}
        </Badge>
      )}
    </Group>
  )
}

function RowMenu({
  row,
  onHistory,
}: {
  row: StaffCostRow
  onHistory: (row: StaffCostRow) => void
}) {
  const { t } = useTranslation()
  return (
    <Menu position="bottom-end" withinPortal>
      <Menu.Target>
        <MoreButton label={t('finance.staffCosts.menu', { name: fullName(row.staff_member) })} />
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Item disabled={!row.cost} onClick={() => onHistory(row)}>
          {t('finance.staffCosts.history')}
        </Menu.Item>
      </Menu.Dropdown>
    </Menu>
  )
}

function StaffCostHistoryDrawer({
  opened,
  row,
  month,
  onClose,
}: {
  opened: boolean
  row: StaffCostRow | undefined
  month: string
  onClose: () => void
}) {
  const cost = row?.cost
  const history = useFinanceStaffCostsHistoryList(cost?.id ?? 0, {
    query: { enabled: opened && cost != null },
  })
  const subject = row && `${fullName(row.staff_member)} · ${formatMonth(month)}`
  return <HistoryDrawer opened={opened} onClose={onClose} subject={subject} history={history} />
}
