import { Modal } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useTranslation } from 'react-i18next'

import {
  useFinanceExpenseGroupsCreate,
  useFinanceExpenseGroupsPartialUpdate,
} from '../../../api/generated/finance/finance'
import type { ExpenseGroup } from '../../../api/generated/model'
import { NameForm } from '../../../components/NameForm'
import { useRefreshExpenseGroups } from './queries'

type Props = { opened: boolean; group?: ExpenseGroup; onClose: () => void }

/** Adds a group, or renames ``group``. */
export function GroupNameModal({ opened, group, onClose }: Props) {
  const { t } = useTranslation()
  const title = group
    ? t('finance.categories.groupForm.renameTitle')
    : t('finance.categories.groupForm.newTitle')

  return (
    <Modal opened={opened} onClose={onClose} title={title}>
      <GroupNameForm group={group} onDone={onClose} />
    </Modal>
  )
}

function GroupNameForm({ group, onDone }: { group?: ExpenseGroup; onDone: () => void }) {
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
  const create = useFinanceExpenseGroupsCreate({ mutation })
  const rename = useFinanceExpenseGroupsPartialUpdate({ mutation })
  const active = group ? rename : create

  return (
    <NameForm
      label={t('finance.categories.groupForm.name')}
      initialName={group?.name}
      pending={active.isPending}
      error={active.error}
      onCancel={onDone}
      onSubmit={(name) =>
        group ? rename.mutate({ id: group.id, data: { name } }) : create.mutate({ data: { name } })
      }
    />
  )
}
