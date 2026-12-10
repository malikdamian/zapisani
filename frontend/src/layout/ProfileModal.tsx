import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Button, Group, Modal, SimpleGrid, Stack, Text, TextInput } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useMemo } from 'react'
import { useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../api/client'
import { getAuthMeRetrieveQueryKey, useAuthMePartialUpdate } from '../api/generated/auth/auth'
import { useCurrentUser } from '../auth/useMe'

// The length of first_name and last_name on Django's user model.
const NAME_MAX_LENGTH = 150

type Props = { opened: boolean; onClose: () => void }

/** The person's own name, shown in the header and in the history of changes. */
export function ProfileModal({ opened, onClose }: Props) {
  const { t } = useTranslation()

  return (
    <Modal opened={opened} onClose={onClose} title={t('profile.title')}>
      <ProfileForm onDone={onClose} />
    </Modal>
  )
}

function ProfileForm({ onDone }: { onDone: () => void }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const queryClient = useQueryClient()

  const schema = useMemo(() => {
    const name = z
      .string()
      .trim()
      .max(NAME_MAX_LENGTH, t('validation.maxLength', { max: NAME_MAX_LENGTH }))
    return z.object({ first_name: name, last_name: name })
  }, [t])
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { first_name: me.first_name, last_name: me.last_name },
  })
  const { errors } = form.formState

  const update = useAuthMePartialUpdate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (updated) => {
        queryClient.setQueryData(getAuthMeRetrieveQueryKey(), updated)
        notifications.show({ color: 'green', message: t('profile.saved') })
        onDone()
      },
      onError: (error) => {
        const fields = apiErrorMessages(error).fields
        if (fields.first_name) form.setError('first_name', { message: fields.first_name })
        if (fields.last_name) form.setError('last_name', { message: fields.last_name })
      },
    },
  })
  const error = update.isError ? apiErrorMessages(update.error) : undefined
  const formError =
    error && (error.message ?? (Object.keys(error.fields).length ? undefined : t('errors.generic')))

  return (
    <form noValidate onSubmit={form.handleSubmit((data) => update.mutate({ data }))}>
      <Stack>
        <Text size="sm" c="dimmed">
          {t('profile.description')}
        </Text>
        {formError && <Alert color="red">{formError}</Alert>}
        <SimpleGrid cols={{ base: 1, xs: 2 }}>
          <TextInput
            label={t('profile.firstName')}
            autoComplete="given-name"
            data-autofocus
            {...form.register('first_name')}
            error={errors.first_name?.message}
          />
          <TextInput
            label={t('profile.lastName')}
            autoComplete="family-name"
            {...form.register('last_name')}
            error={errors.last_name?.message}
          />
        </SimpleGrid>
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={update.isPending}>
            {t('common.save')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
