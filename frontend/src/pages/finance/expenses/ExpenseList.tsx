import {
  Badge,
  Group,
  Loader,
  Paper,
  Stack,
  Text,
  UnstyledButton,
  VisuallyHidden,
} from '@mantine/core'
import { DataTable } from 'mantine-datatable'
import { useTranslation } from 'react-i18next'

import type { Expense } from '../../../api/generated/model'
import { formatDay, formatMoney } from '../../../lib/format'
import type { CategoryName } from './categories'
import { type ExpenseActions, ExpenseRowMenu } from './ExpenseRowMenu'
import { IconPaperclip } from '@tabler/icons-react'

type Props = {
  expenses: Expense[]
  names: Map<number, CategoryName>
  fetching: boolean
  canManage: boolean
  selected: Expense[]
  onSelectedChange: (expenses: Expense[]) => void
  actions: ExpenseActions
  /** False when no cost in the period has VAT, so the column would show only dashes. */
  withVat: boolean
}

/** A table on wider screens; cards on phones, without bulk selection. */
export function ExpenseList(props: Props) {
  return (
    <>
      <Stack visibleFrom="sm">
        <ExpenseTable {...props} />
      </Stack>
      <Stack hiddenFrom="sm" gap="xs">
        <ExpenseCards {...props} />
      </Stack>
    </>
  )
}

function useLabels(names: Map<number, CategoryName>) {
  const { t } = useTranslation()
  return {
    supplier: (expense: Expense) => expense.supplier || t('finance.expenses.noSupplier'),
    category: (expense: Expense) => names.get(expense.category),
    menuLabel: (expense: Expense) =>
      `${formatDay(expense.date)} ${expense.supplier || names.get(expense.category)?.category || ''}`.trim(),
  }
}

function ArchivedBadge() {
  const { t } = useTranslation()
  return (
    <Badge color="gray" variant="light" size="sm">
      {t('finance.expenses.archived')}
    </Badge>
  )
}

function ExpenseTable({
  expenses,
  names,
  fetching,
  canManage,
  selected,
  onSelectedChange,
  actions,
  withVat,
}: Props) {
  const { t } = useTranslation()
  const labels = useLabels(names)

  return (
    <DataTable<Expense>
      records={expenses}
      fetching={fetching}
      minHeight={expenses.length ? undefined : 180}
      noRecordsText={t('finance.expenses.empty')}
      withTableBorder
      borderRadius="md"
      highlightOnHover
      verticalSpacing="sm"
      onRowClick={({ record }) => actions.open(record)}
      selectedRecords={canManage ? selected : undefined}
      onSelectedRecordsChange={canManage ? onSelectedChange : undefined}
      rowStyle={(expense) => (expense.is_archived ? { opacity: 0.6 } : undefined)}
      columns={[
        {
          accessor: 'date',
          title: t('finance.expenses.columns.date'),
          render: (expense) => formatDay(expense.date),
          noWrap: true,
        },
        {
          accessor: 'supplier',
          title: t('finance.expenses.columns.supplier'),
          render: (expense) => (
            <Stack gap={0}>
              <Group gap="xs">
                <Text size="sm" c={expense.supplier ? undefined : 'dimmed'}>
                  {labels.supplier(expense)}
                </Text>
                {expense.is_archived && <ArchivedBadge />}
              </Group>
              {expense.description && (
                <Text size="xs" c="dimmed" lineClamp={1}>
                  {expense.description}
                </Text>
              )}
            </Stack>
          ),
        },
        {
          accessor: 'category',
          title: t('finance.expenses.columns.category'),
          render: (expense) => (
            <Stack gap={0}>
              <Text size="sm">{labels.category(expense)?.category}</Text>
              <Text size="xs" c="dimmed">
                {labels.category(expense)?.group}
              </Text>
            </Stack>
          ),
        },
        {
          accessor: 'payment_method',
          title: t('finance.expenses.columns.paymentMethod'),
          render: (expense) => t(`finance.expenses.paymentMethods.${expense.payment_method}`),
          visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.md})`,
        },
        {
          accessor: 'gross_amount',
          title: t('finance.expenses.columns.gross'),
          textAlign: 'right',
          noWrap: true,
          render: (expense) => formatMoney(expense.gross_amount),
        },
        {
          accessor: 'vat_amount',
          hidden: !withVat,
          title: t('finance.expenses.columns.vat'),
          textAlign: 'right',
          noWrap: true,
          render: (expense) => (expense.vat_amount ? formatMoney(expense.vat_amount) : '–'),
          visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.md})`,
        },
        {
          accessor: 'attachments',
          title: <VisuallyHidden>{t('finance.expenses.columns.attachments')}</VisuallyHidden>,
          render: (expense) =>
            expense.attachments.length > 0 && (
              <Badge
                variant="light"
                color="gray"
                title={t('finance.expenses.attachmentCount', { count: expense.attachments.length })}
                leftSection={<IconPaperclip size={12} />}
              >
                {expense.attachments.length}
              </Badge>
            ),
        },
        {
          accessor: 'actions',
          title: <VisuallyHidden>{t('finance.expenses.columns.actions')}</VisuallyHidden>,
          textAlign: 'right',
          render: (expense) => (
            <ExpenseRowMenu
              expense={expense}
              label={labels.menuLabel(expense)}
              canManage={canManage}
              actions={actions}
            />
          ),
        },
      ]}
    />
  )
}

function ExpenseCards({ expenses, names, fetching, actions }: Props) {
  const { t } = useTranslation()
  const labels = useLabels(names)

  if (expenses.length === 0) {
    return (
      <Text c="dimmed" ta="center" py="xl">
        {fetching ? <Loader size="sm" /> : t('finance.expenses.empty')}
      </Text>
    )
  }
  return expenses.map((expense) => (
    <UnstyledButton key={expense.id} onClick={() => actions.open(expense)}>
      <Paper withBorder p="sm" style={expense.is_archived ? { opacity: 0.6 } : undefined}>
        <Group justify="space-between" wrap="nowrap" align="flex-start">
          <Stack gap={2} style={{ minWidth: 0 }}>
            <Text fw={500} truncate>
              {labels.supplier(expense)}
            </Text>
            <Text size="sm" c="dimmed" truncate>
              {formatDay(expense.date)} · {labels.category(expense)?.category}
            </Text>
            <Group gap={6}>
              {expense.is_archived && <ArchivedBadge />}
              {expense.attachments.length > 0 && (
                <Group gap={2} c="dimmed">
                  <IconPaperclip size={12} />
                  <Text size="xs">{expense.attachments.length}</Text>
                </Group>
              )}
            </Group>
          </Stack>
          <Text fw={600} style={{ whiteSpace: 'nowrap' }}>
            {formatMoney(expense.gross_amount)}
          </Text>
        </Group>
      </Paper>
    </UnstyledButton>
  ))
}
