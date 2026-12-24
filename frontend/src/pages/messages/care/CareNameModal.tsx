import { Button, Group, Modal, Stack, TextInput } from '@mantine/core'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import {
  useMessagingCareSetsCreate,
  useMessagingCareSetsPartialUpdate,
} from '../../../api/generated/messaging/messaging'
import type { CareSet } from '../../../api/generated/model'

type Props = {
  opened: boolean
  onClose: () => void
  /** Undefined: a new set. */
  careSet?: CareSet
  onSaved: (careSet: CareSet) => void
}

/** Adds an empty set or changes the name of one. */
export function CareNameModal(props: Props) {
  const { t } = useTranslation()
  return (
    <Modal
      opened={props.opened}
      onClose={props.onClose}
      title={t(props.careSet ? 'care.rename' : 'care.addTitle')}
    >
      <NameForm {...props} />
    </Modal>
  )
}

function NameForm({ onClose, careSet, onSaved }: Props) {
  const { t } = useTranslation()
  const [name, setName] = useState(careSet?.name ?? '')
  const mutation = {
    meta: { errorHandledInline: true },
    onSuccess: (saved: CareSet) => {
      onSaved(saved)
      onClose()
    },
  }
  const create = useMessagingCareSetsCreate({ mutation })
  const update = useMessagingCareSetsPartialUpdate({ mutation })
  const failure = create.error ?? update.error
  const messages = apiErrorMessages(failure)

  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault()
        if (!name.trim()) return
        if (careSet) update.mutate({ id: careSet.id, data: { name: name.trim() } })
        else create.mutate({ data: { name: name.trim() } })
      }}
    >
      <Stack>
        <TextInput
          label={t('care.name')}
          placeholder={t('care.namePlaceholder')}
          required
          data-autofocus
          autoComplete="off"
          maxLength={100}
          value={name}
          onChange={(event) => setName(event.currentTarget.value)}
          error={failure && (messages.fields.name ?? messages.message ?? t('errors.generic'))}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button
            type="submit"
            disabled={!name.trim()}
            loading={create.isPending || update.isPending}
          >
            {t(careSet ? 'common.save' : 'common.add')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
