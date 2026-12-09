import { ActionIcon, Button, Card, Group, Menu, Stack, Text, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useTranslation } from 'react-i18next'

import { useFinanceRecurringExpenseEntriesConfirmCreate } from '../../../api/generated/finance/finance'
import type { RecurringExpenseOccurrence } from '../../../api/generated/model'
import { formatDay, formatMoney } from '../../../lib/format'
import type { CategoryName } from '../expenses/categories'
import { useRefreshRecurring } from './queries'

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

  return (
    <Stack gap="xs">
      <Title order={2} size="h4">
        {t('finance.recurring.pending.title')}
      </Title>
      {entries.length === 0 && (
        <Text c="dimmed" size="sm">
          {t('finance.recurring.pending.none')}
        </Text>
      )}
      {entries.map((entry) => {
        const recurring = entry.recurring_expense
        const details = [
          t('finance.recurring.pending.due', { date: formatDay(entry.due_date) }),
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
                      onClick={() => confirm.mutate({ id: entry.id, data: {} })}
                    >
                      {t('finance.recurring.pending.confirm')}
                    </Button>
                    <Menu position="bottom-end" withinPortal>
                      <Menu.Target>
                        <ActionIcon
                          variant="subtle"
                          color="gray"
                          aria-label={t('finance.recurring.pending.more', {
                            name: recurring.name,
                          })}
                        >
                          ⋯
                        </ActionIcon>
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
  )
}
