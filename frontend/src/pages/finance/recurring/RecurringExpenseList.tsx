import { ActionIcon, Badge, Box, Card, Group, Menu, Stack, Text } from '@mantine/core'
import { DataTable } from 'mantine-datatable'
import { useTranslation } from 'react-i18next'

import type { RecurringExpense } from '../../../api/generated/model'
import { formatDay, formatMoney } from '../../../lib/format'
import type { CategoryName } from '../expenses/categories'
import { schedule } from './schedule'

export type RecurringActions = {
  open: (recurring: RecurringExpense) => void
  setArchived: (recurring: RecurringExpense, archived: boolean) => void
  showHistory: (recurring: RecurringExpense) => void
}

type Props = {
  records: readonly RecurringExpense[]
  categories: Map<number, CategoryName>
  fetching: boolean
  canManage: boolean
  actions: RecurringActions
}

export function RecurringExpenseList({ records, categories, fetching, canManage, actions }: Props) {
  const { t } = useTranslation()
  const scheduleText = (recurring: RecurringExpense) => {
    const { frequency, day, date, until } = schedule(recurring)
    const text = t(`finance.recurring.schedule.${frequency}`, { day, date })
    return until
      ? t('finance.recurring.schedule.until', { schedule: text, date: formatDay(until) })
      : text
  }
  const nextPayment = (recurring: RecurringExpense, withLabel = false) => {
    if (recurring.is_archived) {
      return (
        <Badge variant="light" color="gray">
          {t('finance.recurring.archived')}
        </Badge>
      )
    }
    if (!recurring.next_due_date) {
      return (
        <Badge variant="light" color="gray">
          {t('finance.recurring.ended')}
        </Badge>
      )
    }
    const date = formatDay(recurring.next_due_date)
    return <Text size="sm">{withLabel ? t('finance.recurring.nextPayment', { date }) : date}</Text>
  }
  const menu = (recurring: RecurringExpense) => (
    <RowMenu recurring={recurring} canManage={canManage} actions={actions} />
  )

  return (
    <>
      <Box visibleFrom="sm">
        <DataTable<RecurringExpense>
          records={[...records]}
          fetching={fetching}
          minHeight={records.length ? undefined : 160}
          noRecordsText={t('finance.recurring.empty')}
          withTableBorder
          borderRadius="md"
          highlightOnHover
          verticalSpacing="sm"
          onRowClick={({ record }) => actions.open(record)}
          rowStyle={(recurring) => (recurring.is_archived ? { opacity: 0.6 } : undefined)}
          columns={[
            {
              accessor: 'name',
              title: t('finance.recurring.columns.name'),
              render: (recurring) => (
                <Stack gap={0}>
                  <Text size="sm" fw={500}>
                    {recurring.name}
                  </Text>
                  {recurring.supplier && (
                    <Text size="xs" c="dimmed">
                      {recurring.supplier}
                    </Text>
                  )}
                </Stack>
              ),
            },
            {
              accessor: 'category',
              title: t('finance.recurring.columns.category'),
              visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.md})`,
              render: (recurring) => categories.get(recurring.category)?.category,
            },
            {
              accessor: 'schedule',
              title: t('finance.recurring.columns.schedule'),
              render: (recurring) => <Text size="sm">{scheduleText(recurring)}</Text>,
            },
            {
              accessor: 'next_due_date',
              title: t('finance.recurring.columns.next'),
              render: (recurring) => nextPayment(recurring),
            },
            {
              accessor: 'gross_amount',
              title: t('finance.recurring.columns.amount'),
              textAlign: 'right',
              render: (recurring) => (
                <Text size="sm" fw={600} style={{ whiteSpace: 'nowrap' }}>
                  {formatMoney(recurring.gross_amount)}
                </Text>
              ),
            },
            {
              accessor: 'actions',
              title: '',
              textAlign: 'right',
              width: 50,
              render: menu,
            },
          ]}
        />
      </Box>

      <Stack hiddenFrom="sm" gap="xs">
        {!fetching && records.length === 0 && (
          <Text c="dimmed">{t('finance.recurring.empty')}</Text>
        )}
        {records.map((recurring) => (
          <Card
            key={recurring.id}
            withBorder
            padding="sm"
            radius="md"
            onClick={() => actions.open(recurring)}
            style={recurring.is_archived ? { opacity: 0.6 } : undefined}
          >
            <Group justify="space-between" wrap="nowrap" align="flex-start">
              <Stack gap={2}>
                <Text fw={500}>{recurring.name}</Text>
                <Text size="sm" c="dimmed">
                  {scheduleText(recurring)}
                </Text>
                {nextPayment(recurring, true)}
              </Stack>
              <Group gap="xs" wrap="nowrap">
                <Text fw={600} style={{ whiteSpace: 'nowrap' }}>
                  {formatMoney(recurring.gross_amount)}
                </Text>
                {menu(recurring)}
              </Group>
            </Group>
          </Card>
        ))}
      </Stack>
    </>
  )
}

function RowMenu({
  recurring,
  canManage,
  actions,
}: {
  recurring: RecurringExpense
  canManage: boolean
  actions: RecurringActions
}) {
  const { t } = useTranslation()
  return (
    // The row opens the recurring expense on click; the menu must not.
    <Box onClick={(event) => event.stopPropagation()}>
      <Menu position="bottom-end" withinPortal>
        <Menu.Target>
          <ActionIcon
            variant="subtle"
            color="gray"
            aria-label={t('finance.recurring.menu', { name: recurring.name })}
          >
            ⋯
          </ActionIcon>
        </Menu.Target>
        <Menu.Dropdown>
          <Menu.Item onClick={() => actions.open(recurring)}>
            {canManage
              ? t('finance.recurring.actions.edit')
              : t('finance.recurring.actions.details')}
          </Menu.Item>
          {canManage && (
            <Menu.Item
              color={recurring.is_archived ? undefined : 'red'}
              onClick={() => actions.setArchived(recurring, !recurring.is_archived)}
            >
              {recurring.is_archived
                ? t('finance.recurring.actions.restore')
                : t('finance.recurring.actions.archive')}
            </Menu.Item>
          )}
          <Menu.Item onClick={() => actions.showHistory(recurring)}>
            {t('finance.recurring.actions.history')}
          </Menu.Item>
        </Menu.Dropdown>
      </Menu>
    </Box>
  )
}
