import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Button, Checkbox, Group, Modal, Stack, TextInput } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMemo, useState } from 'react'
import { useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../../api/client'
import {
  useFinanceRevenueSourcesCreate,
  useFinanceRevenueSourcesPartialUpdate,
} from '../../../api/generated/finance/finance'
import type { RevenueSource } from '../../../api/generated/model'
import { useRefreshRevenue } from '../revenue/queries'

// The length of the name column of revenue sources.
const NAME_MAX_LENGTH = 100

type Props = { opened: boolean; source?: RevenueSource; onClose: () => void }

/** Adds a revenue source, or edits ``source``. */
export function RevenueSourceModal({ opened, source, onClose }: Props) {
  const { t } = useTranslation()
  const title = source
    ? t('finance.revenueSources.form.editTitle')
    : t('finance.revenueSources.form.newTitle')

  return (
    <Modal opened={opened} onClose={onClose} title={title}>
      <RevenueSourceForm source={source} onDone={onClose} />
    </Modal>
  )
}

function RevenueSourceForm({ source, onDone }: { source?: RevenueSource; onDone: () => void }) {
  const { t } = useTranslation()
  const refresh = useRefreshRevenue()
  const schema = useMemo(
    () =>
      z.object({
        name: z
          .string()
          .trim()
          .min(1, t('validation.required'))
          .max(NAME_MAX_LENGTH, t('validation.maxLength', { max: NAME_MAX_LENGTH })),
        tracks_purchase_cost: z.boolean(),
      }),
    [t],
  )
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: {
      name: source?.name ?? '',
      tracks_purchase_cost: source?.tracks_purchase_cost ?? false,
    },
  })
  const [formError, setFormError] = useState<string>()
  const mutation = {
    meta: { errorHandledInline: true },
    onSuccess: () => {
      notifications.show({
        color: 'green',
        message: t('finance.revenueSources.notifications.saved'),
      })
      void refresh()
      onDone()
    },
    onError: (error: unknown) => {
      const messages = apiErrorMessages(error)
      if (messages.fields.name) form.setError('name', { message: messages.fields.name })
      setFormError(messages.message ?? (messages.fields.name ? undefined : t('errors.generic')))
    },
  }
  const create = useFinanceRevenueSourcesCreate({ mutation })
  const update = useFinanceRevenueSourcesPartialUpdate({ mutation })

  return (
    <form
      noValidate
      onSubmit={form.handleSubmit((data) => {
        setFormError(undefined)
        if (source) update.mutate({ id: source.id, data })
        else create.mutate({ data })
      })}
    >
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        <TextInput
          label={t('finance.revenueSources.form.name')}
          data-autofocus
          autoComplete="off"
          {...form.register('name')}
          error={form.formState.errors.name?.message}
        />
        <Checkbox
          label={t('finance.revenueSources.form.tracksPurchaseCost')}
          description={t('finance.revenueSources.form.tracksPurchaseCostHint')}
          {...form.register('tracks_purchase_cost')}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={create.isPending || update.isPending}>
            {source ? t('common.save') : t('common.add')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
