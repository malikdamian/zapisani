import { Alert, Button, Group, Stack, Switch, Text, Title } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'

import {
  useFinanceExpenseGroupsList,
  useFinanceRecurringExpenseEntriesList,
  useFinanceRecurringExpensesHistoryList,
  useFinanceRecurringExpensesList,
  useFinanceRecurringExpensesPartialUpdate,
} from '../../../api/generated/finance/finance'
import type { RecurringExpense, RecurringExpenseOccurrence } from '../../../api/generated/model'
import { useCurrentUser } from '../../../auth/useMe'
import { HistoryDrawer } from '../../../components/HistoryDrawer'
import { categoryNames } from '../expenses/categories'
import { ChangeAndConfirmModal, SkipEntryModal } from './EntryDialogs'
import { MainAction } from '../../../components/MainAction'
import { PendingEntries } from './PendingEntries'
import { useRefreshRecurring } from './queries'
import { RecurringExpenseList } from './RecurringExpenseList'
import { RecurringExpenseModal } from './RecurringExpenseModal'

type Dialog =
  | { kind: 'recurring'; recurring?: RecurringExpense }
  | { kind: 'history'; recurring: RecurringExpense }
  | { kind: 'change' | 'skip'; entry: RecurringExpenseOccurrence }

export function RecurringExpensesPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const canManage = me.permissions.includes('manage_finance')
  const recurring = useFinanceRecurringExpensesList()
  const pending = useFinanceRecurringExpenseEntriesList({ status: 'pending' })
  const groups = useFinanceExpenseGroupsList()
  const categories = useMemo(() => categoryNames(groups.data ?? []), [groups.data])
  const refresh = useRefreshRecurring()
  const [showArchived, setShowArchived] = useState(false)
  // The dialog stays set while it closes, so its content does not vanish mid-animation.
  const [dialog, setDialog] = useState<Dialog>()
  const [dialogOpened, dialogState] = useDisclosure()
  const open = (next: Dialog) => {
    setDialog(next)
    dialogState.open()
  }
  const archive = useFinanceRecurringExpensesPartialUpdate({
    mutation: {
      onSuccess: (changed) => {
        const key = changed.is_archived ? 'archived' : 'restored'
        notifications.show({
          color: 'green',
          message: t(`finance.recurring.notifications.${key}`, { name: changed.name }),
        })
        void refresh()
      },
    },
  })
  const shown = (recurring.data ?? []).filter((item) => showArchived || !item.is_archived)
  const entry = dialog?.kind === 'change' || dialog?.kind === 'skip' ? dialog.entry : undefined

  return (
    <Stack gap="lg">
      <Group justify="space-between" align="flex-start">
        <Text c="dimmed" maw={720}>
          {t('finance.recurring.description')}
        </Text>
        {canManage && (
          <MainAction onClick={() => open({ kind: 'recurring' })}>
            {t('finance.recurring.add')}
          </MainAction>
        )}
      </Group>

      {pending.isError || recurring.isError ? (
        <Alert color="red">
          <Group justify="space-between">
            {t('finance.recurring.loadFailed')}
            <Button
              variant="white"
              color="red"
              size="xs"
              onClick={() => void Promise.all([pending.refetch(), recurring.refetch()])}
            >
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      ) : (
        <>
          {pending.isSuccess && (
            <PendingEntries
              entries={pending.data}
              categories={categories}
              canManage={canManage}
              onChange={(item) => open({ kind: 'change', entry: item })}
              onSkip={(item) => open({ kind: 'skip', entry: item })}
            />
          )}
          <Stack gap="xs">
            <Group justify="space-between">
              <Title order={2} size="h4">
                {t('finance.recurring.title')}
              </Title>
              <Switch
                label={t('finance.recurring.showArchived')}
                checked={showArchived}
                onChange={(event) => setShowArchived(event.currentTarget.checked)}
              />
            </Group>
            <RecurringExpenseList
              records={shown}
              categories={categories}
              fetching={recurring.isPending}
              canManage={canManage}
              actions={{
                open: (item) => open({ kind: 'recurring', recurring: item }),
                setArchived: (item, archived) =>
                  archive.mutate({ id: item.id, data: { is_archived: archived } }),
                showHistory: (item) => open({ kind: 'history', recurring: item }),
              }}
            />
          </Stack>
        </>
      )}

      <RecurringExpenseModal
        opened={dialogOpened && dialog?.kind === 'recurring'}
        recurring={dialog?.kind === 'recurring' ? dialog.recurring : undefined}
        groups={groups.data ?? []}
        readOnly={!canManage}
        onClose={dialogState.close}
      />
      <RecurringHistoryDrawer
        opened={dialogOpened && dialog?.kind === 'history'}
        recurring={dialog?.kind === 'history' ? dialog.recurring : undefined}
        onClose={dialogState.close}
      />
      <ChangeAndConfirmModal
        opened={dialogOpened && dialog?.kind === 'change'}
        entry={entry}
        onClose={dialogState.close}
      />
      <SkipEntryModal
        opened={dialogOpened && dialog?.kind === 'skip'}
        entry={entry}
        onClose={dialogState.close}
      />
    </Stack>
  )
}

function RecurringHistoryDrawer({
  opened,
  recurring,
  onClose,
}: {
  opened: boolean
  recurring: RecurringExpense | undefined
  onClose: () => void
}) {
  const history = useFinanceRecurringExpensesHistoryList(recurring?.id ?? 0, {
    query: { enabled: opened && recurring !== undefined },
  })
  return (
    <HistoryDrawer opened={opened} onClose={onClose} subject={recurring?.name} history={history} />
  )
}
