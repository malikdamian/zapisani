import { Alert, Button, Modal, Stack, Text } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import { useMessagingCareSetsPartialUpdate } from '../../../api/generated/messaging/messaging'
import type { CareSet } from '../../../api/generated/model'
import { StickyFooter } from '../../../components/StickyFooter'
import { ServicePicker } from '../../services/ServicePicker'
import { takenByOthers } from './care'

type Props = {
  opened: boolean
  onClose: () => void
  careSet: CareSet
  all: readonly CareSet[]
  onSaved: (careSet: CareSet) => void
}

export function CareServicesModal(props: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  return (
    <Modal
      opened={props.opened}
      onClose={props.onClose}
      title={t('care.pickerTitle')}
      fullScreen={isPhone}
    >
      <ServicesForm {...props} />
    </Modal>
  )
}

function ServicesForm({ onClose, careSet, all, onSaved }: Props) {
  const { t } = useTranslation()
  const [selected, setSelected] = useState<ReadonlySet<number>>(new Set(careSet.services))
  const update = useMessagingCareSetsPartialUpdate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (saved) => {
        onSaved(saved)
        notifications.show({ color: 'green', message: t('care.notify.servicesSaved') })
        onClose()
      },
    },
  })
  const messages = apiErrorMessages(update.error)

  return (
    <Stack>
      <Text size="sm" c="dimmed">
        {t('care.pickerHint')}
      </Text>
      {update.error && (
        <Alert color="red" role="alert">
          {messages.fields.services ?? messages.message ?? t('errors.generic')}
        </Alert>
      )}
      <ServicePicker
        selected={selected}
        taken={takenByOthers(careSet, all)}
        takenLabel={(name) => t('care.takenBy', { name })}
        onChange={setSelected}
      />
      <StickyFooter justify="flex-end">
        <Button variant="default" onClick={onClose}>
          {t('common.cancel')}
        </Button>
        <Button
          loading={update.isPending}
          onClick={() => update.mutate({ id: careSet.id, data: { services: [...selected] } })}
        >
          {t('common.save')}
        </Button>
      </StickyFooter>
    </Stack>
  )
}
