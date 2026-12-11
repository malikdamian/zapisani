import { Modal, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useTranslation } from 'react-i18next'

import {
  useFinanceExpenseCategoriesCreate,
  useFinanceExpenseCategoriesPartialUpdate,
} from '../../../api/generated/finance/finance'
import type { ExpenseCategory, ExpenseGroup } from '../../../api/generated/model'
import { NameForm } from '../../../components/NameForm'
import { useRefreshExpenseGroups } from './queries'

type Props = {
  opened: boolean
  group: ExpenseGroup | undefined
  category?: ExpenseCategory
  onClose: () => void
}

/** Adds a category to ``group``, or renames ``category``. */
export function CategoryNameModal({ opened, group, category, onClose }: Props) {
  const { t } = useTranslation()
  const title = category
    ? t('finance.categories.categoryForm.renameTitle')
    : t('finance.categories.categoryForm.newTitle')

  return (
    <Modal opened={opened} onClose={onClose} title={title}>
      {group && (
        <Stack>
          <Text size="sm" c="dimmed">
            {t('finance.categories.categoryForm.group', { group: group.name })}
          </Text>
          <CategoryNameForm group={group} category={category} onDone={onClose} />
        </Stack>
      )}
    </Modal>
  )
}

function CategoryNameForm({
  group,
  category,
  onDone,
}: {
  group: ExpenseGroup
  category?: ExpenseCategory
  onDone: () => void
}) {
  const { t } = useTranslation()
  const refresh = useRefreshExpenseGroups()
  const mutation = {
    meta: { errorHandledInline: true },
    onSuccess: () => {
      notifications.show({ color: 'green', message: t('finance.categories.notifications.saved') })
      void refresh()
      onDone()
    },
  }
  const create = useFinanceExpenseCategoriesCreate({ mutation })
  const rename = useFinanceExpenseCategoriesPartialUpdate({ mutation })
  const active = category ? rename : create

  return (
    <NameForm
      label={t('finance.categories.categoryForm.name')}
      initialName={category?.name}
      pending={active.isPending}
      error={active.error}
      onCancel={onDone}
      onSubmit={(name) =>
        category
          ? rename.mutate({ id: category.id, data: { name } })
          : create.mutate({ data: { group: group.id, name } })
      }
    />
  )
}
