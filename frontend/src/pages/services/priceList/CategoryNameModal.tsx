import { Modal } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useTranslation } from 'react-i18next'

import {
  useServicesCategoriesCreate,
  useServicesCategoriesPartialUpdate,
} from '../../../api/generated/services/services'
import type { ServiceCategory } from '../../../api/generated/model'
import { NameForm } from '../../../components/NameForm'
import { useRefreshPriceList } from './queries'

type Props = { opened: boolean; category?: ServiceCategory; onClose: () => void }

/** Adds a category, or renames ``category``. */
export function CategoryNameModal({ opened, category, onClose }: Props) {
  const { t } = useTranslation()
  const title = category
    ? t('services.categoryForm.renameTitle')
    : t('services.categoryForm.newTitle')

  return (
    <Modal opened={opened} onClose={onClose} title={title}>
      <CategoryNameForm key={category?.id ?? 'new'} category={category} onDone={onClose} />
    </Modal>
  )
}

function CategoryNameForm({
  category,
  onDone,
}: {
  category?: ServiceCategory
  onDone: () => void
}) {
  const { t } = useTranslation()
  const refresh = useRefreshPriceList()
  const mutation = {
    meta: { errorHandledInline: true },
    onSuccess: () => {
      notifications.show({ color: 'green', message: t('services.notifications.saved') })
      void refresh()
      onDone()
    },
  }
  const create = useServicesCategoriesCreate({ mutation })
  const rename = useServicesCategoriesPartialUpdate({ mutation })
  const active = category ? rename : create

  return (
    <NameForm
      label={t('services.categoryForm.name')}
      initialName={category?.name}
      pending={active.isPending}
      error={active.error}
      onCancel={onDone}
      onSubmit={(name) =>
        category
          ? rename.mutate({ id: category.id, data: { name } })
          : create.mutate({ data: { name } })
      }
    />
  )
}
