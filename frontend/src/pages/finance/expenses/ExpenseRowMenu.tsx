import { ActionIcon, Box, Menu } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { Expense } from '../../../api/generated/model'

export type ExpenseActions = {
  open: (expense: Expense) => void
  setArchived: (expense: Expense, archived: boolean) => void
  showHistory: (expense: Expense) => void
}

type Props = { expense: Expense; label: string; canManage: boolean; actions: ExpenseActions }

export function ExpenseRowMenu({ expense, label, canManage, actions }: Props) {
  const { t } = useTranslation()

  return (
    // The row opens the expense on click; the menu must not.
    <Box onClick={(event) => event.stopPropagation()}>
      <Menu position="bottom-end" withinPortal>
        <Menu.Target>
          <ActionIcon
            variant="subtle"
            color="gray"
            aria-label={t('finance.expenses.menu', { name: label })}
          >
            ⋯
          </ActionIcon>
        </Menu.Target>
        <Menu.Dropdown>
          <Menu.Item onClick={() => actions.open(expense)}>
            {canManage ? t('finance.expenses.actions.edit') : t('finance.expenses.actions.details')}
          </Menu.Item>
          {canManage && (
            <Menu.Item
              color={expense.is_archived ? undefined : 'red'}
              onClick={() => actions.setArchived(expense, !expense.is_archived)}
            >
              {expense.is_archived
                ? t('finance.expenses.actions.restore')
                : t('finance.expenses.actions.archive')}
            </Menu.Item>
          )}
          <Menu.Item onClick={() => actions.showHistory(expense)}>
            {t('finance.expenses.actions.history')}
          </Menu.Item>
        </Menu.Dropdown>
      </Menu>
    </Box>
  )
}
