import { Alert, Button, Group, Modal, Radio, Select, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import type { ArchivedCategoryServicesEnum, ServiceCategory } from '../../../api/generated/model'
import { useServicesCategoriesArchiveCreate } from '../../../api/generated/services/services'
import { useRefreshPriceList } from './queries'

type Props = {
  opened: boolean
  category?: ServiceCategory
  /** The categories the services may move to. */
  categories: readonly ServiceCategory[]
  onClose: () => void
}

/** Archives a category with active services: with them, or after moving them elsewhere. */
export function ArchiveCategoryModal({ opened, category, categories, onClose }: Props) {
  const { t } = useTranslation()

  return (
    <Modal opened={opened} onClose={onClose} title={t('services.archiveForm.title')}>
      {category && (
        <ArchiveCategoryForm
          key={category.id}
          category={category}
          targets={categories.filter((other) => other.id !== category.id && !other.is_archived)}
          onDone={onClose}
        />
      )}
    </Modal>
  )
}

function ArchiveCategoryForm({
  category,
  targets,
  onDone,
}: {
  category: ServiceCategory
  targets: readonly ServiceCategory[]
  onDone: () => void
}) {
  const { t } = useTranslation()
  const refresh = useRefreshPriceList()
  const [choice, setChoice] = useState<ArchivedCategoryServicesEnum>('archive')
  const [target, setTarget] = useState<string | null>(null)
  const [targetError, setTargetError] = useState<string>()
  const count = category.services.filter((service) => !service.is_archived).length
  const archive = useServicesCategoriesArchiveCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: () => {
        notifications.show({
          color: 'green',
          message: t('services.notifications.archived', { name: category.name }),
        })
        void refresh()
        onDone()
      },
      onError: (error) => setTargetError(apiErrorMessages(error).fields.category),
    },
  })
  const messages = archive.error ? apiErrorMessages(archive.error) : undefined
  const formError =
    messages && !messages.fields.category ? (messages.message ?? t('errors.generic')) : undefined

  const submit = () => {
    if (choice === 'move' && !target) {
      setTargetError(t('validation.required'))
      return
    }
    setTargetError(undefined)
    archive.mutate({
      id: category.id,
      data:
        choice === 'move' ? { services: choice, category: Number(target) } : { services: choice },
    })
  }

  return (
    <Stack>
      {formError && <Alert color="red">{formError}</Alert>}
      <Text>{t('services.archiveForm.intro', { name: category.name, count })}</Text>
      <Radio.Group
        value={choice}
        onChange={(value) => setChoice(value as ArchivedCategoryServicesEnum)}
      >
        <Stack gap="sm">
          <Radio value="archive" label={t('services.archiveForm.archive')} />
          <Radio
            value="move"
            label={t('services.archiveForm.move')}
            disabled={targets.length === 0}
          />
        </Stack>
      </Radio.Group>
      {choice === 'move' && (
        <Select
          label={t('services.archiveForm.target')}
          data={targets.map((other) => ({ value: String(other.id), label: other.name }))}
          value={target}
          onChange={setTarget}
          searchable
          error={targetError}
        />
      )}
      <Group justify="flex-end">
        <Button variant="default" onClick={onDone}>
          {t('common.cancel')}
        </Button>
        <Button color="red" loading={archive.isPending} onClick={submit}>
          {t('services.archiveForm.submit')}
        </Button>
      </Group>
    </Stack>
  )
}
