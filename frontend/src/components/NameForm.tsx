import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Button, Group, Stack, TextInput } from '@mantine/core'
import { useEffect, useMemo } from 'react'
import { useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../api/client'

// The length of the name columns of the named lists (categories, station types, ...).
const NAME_MAX_LENGTH = 100

type Props = {
  label: string
  initialName?: string
  pending: boolean
  error: unknown
  onSubmit: (name: string) => void
  onCancel: () => void
}

/** A form with one name field, for adding and renaming items of a list. */
export function NameForm({ label, initialName = '', pending, error, onSubmit, onCancel }: Props) {
  const { t } = useTranslation()
  const schema = useMemo(
    () =>
      z.object({
        name: z
          .string()
          .trim()
          .min(1, t('validation.required'))
          .max(NAME_MAX_LENGTH, t('validation.maxLength', { max: NAME_MAX_LENGTH })),
      }),
    [t],
  )
  const form = useForm({ resolver: zodResolver(schema), defaultValues: { name: initialName } })
  const messages = error ? apiErrorMessages(error) : undefined
  const fieldError = messages?.fields.name
  const formError = messages && (messages.message ?? (fieldError ? undefined : t('errors.generic')))

  useEffect(() => {
    if (fieldError) form.setError('name', { message: fieldError })
  }, [fieldError, form])

  return (
    <form noValidate onSubmit={form.handleSubmit(({ name }) => onSubmit(name))}>
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        <TextInput
          label={label}
          data-autofocus
          autoComplete="off"
          {...form.register('name')}
          error={form.formState.errors.name?.message}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onCancel}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={pending}>
            {initialName ? t('common.save') : t('common.add')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
