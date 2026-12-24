import { Alert, Button, Group, Modal, Stack, Text, Textarea } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import { useSignedFormsVoidCreate } from '../../../api/generated/signed-forms/signed-forms'

type Props = { form: number; opened: boolean; onClose: () => void; onDone: () => void }

export function VoidFormModal({ form, opened, onClose, onDone }: Props) {
  const { t } = useTranslation()
  const [reason, setReason] = useState('')
  const [error, setError] = useState<string>()
  const voidForm = useSignedFormsVoidCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: () => {
        notifications.show({ color: 'green', message: t('visitForms.void.done') })
        onClose()
        onDone()
      },
      onError: (problem) => {
        const { message, fields } = apiErrorMessages(problem)
        setError(message ?? Object.values(fields)[0] ?? t('errors.generic'))
      },
    },
  })
  return (
    <Modal opened={opened} onClose={onClose} title={t('visitForms.void.title')}>
      <Stack>
        <Text size="sm">{t('visitForms.void.hint')}</Text>
        <Textarea
          label={t('visitForms.void.reason')}
          value={reason}
          onChange={(event) => setReason(event.currentTarget.value)}
          maxLength={500}
          autosize
          minRows={2}
          data-autofocus
        />
        {error && <Alert color="red">{error}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button
            color="red"
            disabled={!reason.trim()}
            loading={voidForm.isPending}
            onClick={() => voidForm.mutate({ id: form, data: { reason: reason.trim() } })}
          >
            {t('visitForms.void.button')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}
