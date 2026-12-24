import { Button, Group, PasswordInput, Skeleton, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import {
  getTreatmentSettingsRetrieveQueryKey,
  useTreatmentSettingsPartialUpdate,
  useTreatmentSettingsRetrieve,
} from '../../../api/generated/treatments/treatments'
import { isPin } from './pin'
import { LoadFailed, Section } from './Section'

/** The salon's PIN, which unlocks a device after a client signed on it (ADR 014). */
export function PinSection() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const settings = useTreatmentSettingsRetrieve()
  const [pin, setPin] = useState('')
  const [error, setError] = useState<string>()
  const update = useTreatmentSettingsPartialUpdate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (saved) => {
        queryClient.setQueryData(getTreatmentSettingsRetrieveQueryKey(), saved)
        setPin('')
        notifications.show({ color: 'green', message: t('forms.pin.saved') })
      },
      onError: (problem) => {
        const { message, fields } = apiErrorMessages(problem)
        setError(fields.signing_pin ?? message ?? t('errors.generic'))
      },
    },
  })
  const save = (event: FormEvent) => {
    event.preventDefault()
    if (!isPin(pin)) {
      setError(t('forms.pin.invalid'))
      return
    }
    update.mutate({ data: { signing_pin: pin } })
  }
  const isSet = settings.data?.has_signing_pin

  return (
    <Section title={t('forms.pin.title')} description={t('forms.pin.description')}>
      {settings.isError && <LoadFailed onRetry={() => void settings.refetch()} />}
      {settings.isPending && <Skeleton h={90} />}
      {settings.data && (
        <form onSubmit={save} noValidate>
          <Stack gap="sm">
            <Text size="sm" fw={500}>
              {t(isSet ? 'forms.pin.isSet' : 'forms.pin.notSet')}
            </Text>
            <PasswordInput
              maw={420}
              label={t('forms.pin.new')}
              description={t('forms.pin.hint')}
              inputMode="numeric"
              // Browsers would otherwise offer the person's own password here.
              autoComplete="one-time-code"
              value={pin}
              onChange={(event) => {
                setPin(event.currentTarget.value)
                setError(undefined)
              }}
              error={error}
            />
            <Group>
              <Button type="submit" variant="default" loading={update.isPending}>
                {t(isSet ? 'forms.pin.change' : 'forms.pin.set')}
              </Button>
            </Group>
          </Stack>
        </form>
      )}
    </Section>
  )
}
