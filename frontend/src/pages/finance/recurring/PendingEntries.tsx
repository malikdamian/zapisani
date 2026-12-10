import { Button, Card, Group, Menu, Stack, Text, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useTranslation } from 'react-i18next'

import {
  useFinanceRecurringExpenseEntriesConfirmAllCreate,
  useFinanceRecurringExpenseEntriesConfirmCreate,
} from '../../../api/generated/finance/finance'
import type { RecurringExpenseOccurrence } from '../../../api/generated/model'
import { MoreButton } from '../../../components/MoreButton'
import { formatDay, formatMoney, formatMonth } from '../../../lib/format'
import type { CategoryName } from '../expenses/categories'
import { useRefreshRecurring } from './queries'
import { daysOverdue, entriesByMonth, entriesTotal, today } from './schedule'

type Props = {
  entries: readonly RecurringExpenseOccurrence[]
  categories: Map<number, CategoryName>
  canManage: boolean
  onChange: (entry: RecurringExpenseOccurrence) => void
  onSkip: (entry: RecurringExpenseOccurrence) => void
}

/** "Do zatwierdzenia": each entry becomes an expense only when confirmed here. */
export function PendingEntries({ entries, categories, canManage, onChange, onSkip }: Props) {
  const { t } = useTranslation()
  const refresh = useRefreshRecurring()
  const confirm = useFinanceRecurringExpenseEntriesConfirmCreate({
    mutation: {
      onSuccess: (confirmed) => {
        notifications.show({
          color: 'green',
          message: t('finance.recurring.pending.confirmed', {
            name: confirmed.recurring_expense.name,
            amount: formatMoney(confirmed.recurring_expense.gross_amount),
          }),
        })
        void refresh()
      },
    },
  })
  const confirmAll = useFinanceRecurringExpenseEntriesConfirmAllCreate({
    mutation: {
      onSuccess: (confirmed) => {
        notifications.show({
          color: 'green',
          message: t('finance.recurring.pending.confirmedAll', {
            count: confirmed.length,
            amount: formatMoney(entriesTotal(confirmed)),
          }),
        })
        void refresh()
      },
    },
  })
  const day = today()

  return (
    <Stack gap="xs">
      <Group justify="space-between" gap="sm">
        <Title order={2} size="h4">
          {t('finance.recurring.pending.title')}
        </Title>
        {canManage && entries.length > 1 && (
          <Button
            size="xs"
            variant="light"
            loading={confirmAll.isPending}
            disabled={confirm.isPending}
            onClick={() => confirmAll.mutate({ data: { ids: entries.map((entry) => entry.id) } })}
          >
            {t('finance.recurring.pending.confirmAll', { count: entries.length })}
          </Button>
        )}
      </Group>
      {entries.length === 0 && (
        <Text c="dimmed" size="sm">
          {t('finance.recurring.pending.none')}
        </Text>
      )}
      {entriesByMonth(entries).map((month) => (
        <Stack key={month.month} gap="xs">
          <Group justify="space-between" gap="sm" mt="xs">
            <Text size="sm" fw={600} tt="capitalize">
              {formatMonth(month.month)}
            </Text>
            <Text size="sm" c="dimmed">
              {formatMoney(month.total)}
            </Text>
          </Group>
          {month.entries.map((entry) => {
            const recurring = entry.recurring_expense
            const late = daysOverdue(entry.due_date, day)
            const details = [
              late > 0
                ? t('finance.recurring.pending.due', { date: formatDay(entry.due_date) })
                : t('finance.recurring.pending.dueToday'),
              categories.get(recurring.category)?.category,
              recurring.supplier,
            ]
            return (
              <Card key={entry.id} withBorder padding="sm" radius="md">
                <Group justify="space-between" gap="sm">
                  <Stack gap={2}>
                    <Text fw={500}>{recurring.name}</Text>
                    <Text size="sm" c="dimmed">
                      {details.filter(Boolean).join(' · ')}
                    </Text>
                    {late > 0 && (
                      <Text size="sm" c="orange.8" fw={500}>
                        {t('finance.recurring.pending.overdue', { count: late })}
                      </Text>
                    )}
                  </Stack>
                  <Group gap="xs" wrap="nowrap">
                    <Text fw={600} style={{ whiteSpace: 'nowrap' }}>
                      {formatMoney(recurring.gross_amount)}
                    </Text>
                    {canManage && (
                      <>
                        <Button
                          size="xs"
                          loading={confirm.isPending && confirm.variables.id === entry.id}
                          disabled={confirmAll.isPending}
                          onClick={() => confirm.mutate({ id: entry.id, data: {} })}
                        >
                          {t('finance.recurring.pending.confirm')}
                        </Button>
                        <Menu position="bottom-end" withinPortal>
                          <Menu.Target>
                            <MoreButton
                              label={t('finance.recurring.pending.more', { name: recurring.name })}
                            />
                          </Menu.Target>
                          <Menu.Dropdown>
                            <Menu.Item onClick={() => onChange(entry)}>
                              {t('finance.recurring.pending.change')}
                            </Menu.Item>
                            <Menu.Item color="red" onClick={() => onSkip(entry)}>
                              {t('finance.recurring.pending.skip')}
                            </Menu.Item>
                          </Menu.Dropdown>
                        </Menu>
                      </>
                    )}
                  </Group>
                </Group>
              </Card>
            )
          })}
        </Stack>
      ))}
    </Stack>
  )
}
