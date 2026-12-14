import { Alert, Button, Group, Stack, Text } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { keepPreviousData } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'

import {
  getFinanceExpensesExportRetrieveUrl,
  useFinanceExpenseGroupsList,
  useFinanceExpensesBulkCreate,
  useFinanceExpensesList,
  useFinanceExpensesPartialUpdate,
  useFinanceExpensesSummaryRetrieve,
} from '../../../api/generated/finance/finance'
import type { Expense, ExpenseBulkActionEnum } from '../../../api/generated/model'
import { useCurrentUser } from '../../../auth/useMe'
import { formatMoney } from '../../../lib/format'
import { ExportMenu } from '../ExportMenu'
import { BulkActions } from './BulkActions'
import { categoryNames } from './categories'
import { PendingRecurringBanner } from '../recurring/PendingRecurringBanner'
import { MainAction } from '../../../components/MainAction'
import { ExpenseFiltersBar } from './ExpenseFiltersBar'
import { ExpenseHistoryDrawer } from './ExpenseHistoryDrawer'
import { ExpenseList } from './ExpenseList'
import { ExpenseModal } from './ExpenseModal'
import type { ExpenseActions } from './ExpenseRowMenu'
import { apiParams, type ExpenseFilters, filtersToSearchParams, parseFilters } from './filters'
import { useRefreshExpenses } from './queries'

type Dialog = { kind: 'expense'; expense?: Expense } | { kind: 'history'; expense: Expense }

export function ExpensesPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const canManage = me.permissions.includes('manage_finance')
  const canExport = me.permissions.includes('export_data')
  const [searchParams, setSearchParams] = useSearchParams()
  const filters = parseFilters(searchParams)
  const params = apiParams(filters)
  const query = { query: { placeholderData: keepPreviousData } }
  const expenses = useFinanceExpensesList(params, query)
  const summary = useFinanceExpensesSummaryRetrieve(params, query)
  const groups = useFinanceExpenseGroupsList()
  const names = useMemo(() => categoryNames(groups.data ?? []), [groups.data])
  const refresh = useRefreshExpenses()
  const [selected, setSelected] = useState<Expense[]>([])
  // The period changes in the module header; rows picked in another period are dropped.
  const periodKey = `${filters.period.start}:${filters.period.end}`
  const [selectedIn, setSelectedIn] = useState(periodKey)
  if (selectedIn !== periodKey) {
    setSelectedIn(periodKey)
    setSelected([])
  }
  // The dialog stays set while it closes, so its content does not vanish mid-animation.
  const [dialog, setDialog] = useState<Dialog>()
  const [dialogOpened, dialogState] = useDisclosure()

  const changeFilters = (next: ExpenseFilters) => {
    setSelected([])
    setSearchParams(filtersToSearchParams(next), { replace: true })
  }
  const open = (next: Dialog) => {
    setDialog(next)
    dialogState.open()
  }

  const archive = useFinanceExpensesPartialUpdate({
    mutation: {
      onSuccess: (expense) => {
        const key = expense.is_archived ? 'archived' : 'restored'
        notifications.show({ color: 'green', message: t(`finance.expenses.notifications.${key}`) })
        void refresh()
      },
    },
  })
  const bulk = useFinanceExpensesBulkCreate({
    mutation: {
      onSuccess: (_, { data }) => {
        notifications.show({
          color: 'green',
          message: t('finance.expenses.bulk.done', { count: data.ids.length }),
        })
        setSelected([])
        void refresh()
      },
    },
  })

  const actions: ExpenseActions = {
    open: (expense) => open({ kind: 'expense', expense }),
    setArchived: (expense, archived) =>
      archive.mutate({ id: expense.id, data: { is_archived: archived } }),
    showHistory: (expense) => open({ kind: 'history', expense }),
  }
  const runBulk = (action: ExpenseBulkActionEnum, category?: number) =>
    bulk.mutate({ data: { ids: selected.map((expense) => expense.id), action, category } })

  return (
    <Stack>
      <Group justify="space-between">
        <Text c="dimmed">{t('finance.expenses.description')}</Text>
        <Group gap="xs">
          {canExport && (
            <ExportMenu
              // The file has no "archived" column, so it leaves archived expenses out.
              url={(file_type) =>
                getFinanceExpensesExportRetrieveUrl({ ...params, is_archived: false, file_type })
              }
              disabled={summary.data?.count === 0}
            />
          )}
          {canManage && (
            <MainAction onClick={() => open({ kind: 'expense' })}>
              {t('finance.expenses.add')}
            </MainAction>
          )}
        </Group>
      </Group>

      <PendingRecurringBanner />

      <ExpenseFiltersBar filters={filters} groups={groups.data ?? []} onChange={changeFilters} />

      {summary.data && (
        <Text>
          <Text span fw={600}>
            {t('finance.expenses.summary.total', { amount: formatMoney(summary.data.gross_total) })}
          </Text>
          <Text span c="dimmed">
            {' · '}
            {t('finance.expenses.summary.vat', { amount: formatMoney(summary.data.vat_total) })}
            {' · '}
            {t('finance.expenses.summary.count', { count: summary.data.count })}
          </Text>
        </Text>
      )}

      {canManage && selected.length > 0 && (
        <BulkActions
          selected={selected}
          groups={groups.data ?? []}
          pending={bulk.isPending}
          onAction={runBulk}
          onClear={() => setSelected([])}
        />
      )}

      {expenses.isError ? (
        <Alert color="red">
          <Group justify="space-between">
            {t('finance.expenses.loadFailed')}
            <Button variant="white" color="red" size="xs" onClick={() => void expenses.refetch()}>
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      ) : (
        <ExpenseList
          expenses={expenses.data ?? []}
          names={names}
          fetching={expenses.isFetching}
          canManage={canManage}
          selected={selected}
          onSelectedChange={setSelected}
          actions={actions}
          withVat={Number(summary.data?.vat_total ?? 0) > 0}
        />
      )}

      <ExpenseModal
        opened={dialogOpened && dialog?.kind === 'expense'}
        expense={dialog?.kind === 'expense' ? dialog.expense : undefined}
        groups={groups.data ?? []}
        readOnly={!canManage}
        onClose={dialogState.close}
      />
      <ExpenseHistoryDrawer
        opened={dialogOpened && dialog?.kind === 'history'}
        expense={dialog?.kind === 'history' ? dialog.expense : undefined}
        onClose={dialogState.close}
      />
    </Stack>
  )
}
