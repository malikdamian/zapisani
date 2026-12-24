import { Alert, Button, Modal, Stack, Text } from '@mantine/core'
import { IconSignature } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import { useBookingsFormsHandOver } from '../../../api/generated/bookings/bookings'
import type { Booking } from '../../../api/generated/model'
import { lockDevice } from '../../../auth/deviceLock'
import { clientName } from '../../clients/clients'

type Props = { booking: Booking; forms: string; opened: boolean; onClose: () => void }

export function HandOverModal({ booking, forms, opened, onClose }: Props) {
  const { t } = useTranslation()
  const [error, setError] = useState<string>()
  const handOver = useBookingsFormsHandOver({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: lockDevice,
      onError: (problem) => {
        const { message, fields } = apiErrorMessages(problem)
        setError(message ?? Object.values(fields)[0] ?? t('errors.generic'))
      },
    },
  })
  return (
    <Modal opened={opened} onClose={onClose} title={t('visitForms.handOver.title')}>
      <Stack gap="md">
        <Text c="dimmed" size="sm">
          {[clientName(booking.client_info), forms].filter(Boolean).join(' · ')}
        </Text>
        <Text>{t('visitForms.handOver.device')}</Text>
        {error && <Alert color="red">{error}</Alert>}
        <Button
          leftSection={<IconSignature size={16} />}
          loading={handOver.isPending}
          onClick={() => {
            setError(undefined)
            handOver.mutate({ id: booking.id, data: { mode: 'device' } })
          }}
        >
          {t('visitForms.handOver.open')}
        </Button>
      </Stack>
    </Modal>
  )
}
