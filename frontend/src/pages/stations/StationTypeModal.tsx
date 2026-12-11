import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Button, Group, Modal, NumberInput, Stack, TextInput } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMemo, useState } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../api/client'
import type { StationType } from '../../api/generated/model'
import {
  useStationsTypesCreate,
  useStationsTypesPartialUpdate,
} from '../../api/generated/stations/stations'
import { useRefreshStationTypes } from './queries'
import { MAX_STATIONS, MIN_STATIONS, stationsToArchive } from './stations'

// The length of the name column of station types.
const NAME_MAX_LENGTH = 100

type Props = { opened: boolean; stationType?: StationType; onClose: () => void }

/** Adds a station type with its number of stations, or changes ``stationType``. */
export function StationTypeModal({ opened, stationType, onClose }: Props) {
  const { t } = useTranslation()
  const title = stationType ? t('stations.typeForm.editTitle') : t('stations.typeForm.newTitle')

  return (
    <Modal opened={opened} onClose={onClose} title={title}>
      <StationTypeForm key={stationType?.id ?? 'new'} stationType={stationType} onDone={onClose} />
    </Modal>
  )
}

function StationTypeForm({
  stationType,
  onDone,
}: {
  stationType?: StationType
  onDone: () => void
}) {
  const { t } = useTranslation()
  const refresh = useRefreshStationTypes()
  const schema = useMemo(() => {
    const range = t('stations.typeForm.countRange', { min: MIN_STATIONS, max: MAX_STATIONS })
    return z.object({
      name: z
        .string()
        .trim()
        .min(1, t('validation.required'))
        .max(NAME_MAX_LENGTH, t('validation.maxLength', { max: NAME_MAX_LENGTH })),
      count: z
        .number({ error: t('validation.required') })
        .int({ error: range })
        .min(MIN_STATIONS, range)
        .max(MAX_STATIONS, range),
    })
  }, [t])
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { name: stationType?.name ?? '', count: stationType?.count ?? MIN_STATIONS },
  })
  const [formError, setFormError] = useState<string>()
  const [name, count] = useWatch({ control: form.control, name: ['name', 'count'] })
  const archived = stationType ? stationsToArchive(stationType.units, count) : []
  const mutation = {
    meta: { errorHandledInline: true },
    onSuccess: () => {
      notifications.show({ color: 'green', message: t('stations.notifications.saved') })
      void refresh()
      onDone()
    },
    onError: (error: unknown) => {
      const messages = apiErrorMessages(error)
      for (const field of ['name', 'count'] as const) {
        const message = messages.fields[field]
        if (message) form.setError(field, { message })
      }
      const fieldError = messages.fields.name ?? messages.fields.count
      setFormError(messages.message ?? (fieldError ? undefined : t('errors.generic')))
    },
  }
  const create = useStationsTypesCreate({ mutation })
  const update = useStationsTypesPartialUpdate({ mutation })
  const { errors } = form.formState

  return (
    <form
      noValidate
      onSubmit={form.handleSubmit((data) => {
        setFormError(undefined)
        if (stationType) update.mutate({ id: stationType.id, data })
        else create.mutate({ data })
      })}
    >
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        <TextInput
          label={t('stations.typeForm.name')}
          placeholder={t('stations.typeForm.namePlaceholder')}
          required
          data-autofocus
          autoComplete="off"
          {...form.register('name')}
          error={errors.name?.message}
        />
        <Controller
          control={form.control}
          name="count"
          render={({ field }) => (
            <NumberInput
              label={t('stations.typeForm.count')}
              description={
                stationType
                  ? undefined
                  : t('stations.typeForm.countHint', {
                      name: name.trim() || t('stations.typeForm.namePlaceholderShort'),
                    })
              }
              required
              min={MIN_STATIONS}
              max={MAX_STATIONS}
              allowDecimal={false}
              allowNegative={false}
              value={Number.isNaN(field.value) ? '' : field.value}
              onChange={(value) => field.onChange(typeof value === 'number' ? value : Number.NaN)}
              onBlur={field.onBlur}
              error={errors.count?.message}
            />
          )}
        />
        {archived.length > 0 && (
          <Alert color="orange">
            {t('stations.typeForm.archiveHint', {
              names: archived.map((station) => station.name).join(', '),
            })}
          </Alert>
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={create.isPending || update.isPending}>
            {stationType ? t('common.save') : t('common.add')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
