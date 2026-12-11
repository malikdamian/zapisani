import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Button, Group, Modal, Stack, TextInput } from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { useMemo, useState } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../../api/client'
import type { ClosedDay } from '../../../api/generated/model'
import {
  useSchedulingClosedDaysCreate,
  useSchedulingClosedDaysPartialUpdate,
} from '../../../api/generated/scheduling/scheduling'
import { useRefreshClosedDays } from './queries'

// The length of ClosedDay.name.
const NAME_MAX_LENGTH = 100

type Props = {
  opened: boolean
  day: ClosedDay | undefined
  /** The first date offered for a new day. */
  defaultDate: string
  onClose: () => void
}

/** Adds a closed day, or changes ``day``. */
export function ClosedDayModal({ opened, day, defaultDate, onClose }: Props) {
  const { t } = useTranslation()
  const title = day ? t('salon.closedDays.editTitle') : t('salon.closedDays.newTitle')
  return (
    <Modal opened={opened} onClose={onClose} title={title}>
      <ClosedDayForm key={day?.id ?? 'new'} day={day} defaultDate={defaultDate} onDone={onClose} />
    </Modal>
  )
}

function ClosedDayForm({
  day,
  defaultDate,
  onDone,
}: Omit<Props, 'opened' | 'onClose'> & { onDone: () => void }) {
  const { t } = useTranslation()
  const refresh = useRefreshClosedDays()
  const schema = useMemo(
    () =>
      z.object({
        date: z.string().min(1, t('validation.required')),
        name: z
          .string()
          .trim()
          .max(NAME_MAX_LENGTH, t('validation.maxLength', { max: NAME_MAX_LENGTH })),
      }),
    [t],
  )
  type FormValues = z.infer<typeof schema>
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { date: day?.date ?? defaultDate, name: day?.name ?? '' },
  })
  const [formError, setFormError] = useState<string>()

  const mutation = {
    meta: { errorHandledInline: true },
    onSuccess: () => {
      notifications.show({ color: 'green', message: t('salon.closedDays.saved') })
      void refresh()
      onDone()
    },
    onError: (error: unknown) => {
      const messages = apiErrorMessages(error)
      const fields = Object.entries(messages.fields)
      for (const [field, message] of fields) {
        if (field in form.getValues()) form.setError(field as keyof FormValues, { message })
      }
      setFormError(messages.message ?? (fields.length ? undefined : t('errors.generic')))
    },
  }
  const create = useSchedulingClosedDaysCreate({ mutation })
  const update = useSchedulingClosedDaysPartialUpdate({ mutation })

  const submit = (values: FormValues) => {
    setFormError(undefined)
    if (day) update.mutate({ id: day.id, data: values })
    else create.mutate({ data: values })
  }
  const { errors } = form.formState

  return (
    <form noValidate onSubmit={form.handleSubmit(submit)}>
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        <Controller
          control={form.control}
          name="date"
          render={({ field }) => (
            <DatePickerInput
              label={t('salon.closedDays.date')}
              valueFormat="DD.MM.YYYY"
              value={field.value || null}
              onChange={(value) => field.onChange(value ?? '')}
              error={errors.date?.message}
              required
            />
          )}
        />
        <TextInput
          label={t('salon.closedDays.name')}
          placeholder={t('salon.closedDays.namePlaceholder')}
          autoComplete="off"
          {...form.register('name')}
          error={errors.name?.message}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={create.isPending || update.isPending}>
            {day ? t('common.save') : t('common.add')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
