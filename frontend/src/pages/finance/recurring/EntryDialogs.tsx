import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Button, Group, Modal, Stack, Text, TextInput } from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { useMemo, useState } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../../api/client'
import {
  useFinanceRecurringExpenseEntriesConfirmCreate,
  useFinanceRecurringExpenseEntriesSkipCreate,
} from '../../../api/generated/finance/finance'
import type { RecurringExpenseOccurrence } from '../../../api/generated/model'
import { formatDay, formatMoney } from '../../../lib/format'
import { amountInputValue, parseAmount, toCents } from '../../../lib/money'
import { useRefreshRecurring } from './queries'

type Props = {
  opened: boolean
  entry: RecurringExpenseOccurrence | undefined
  onClose: () => void
}

/** Confirms an entry with another amount or date, e.g. an electricity bill. */
export function ChangeAndConfirmModal({ opened, entry, onClose }: Props) {
  const { t } = useTranslation()
  return (
    <Modal opened={opened} onClose={onClose} title={t('finance.recurring.pending.changeTitle')}>
      {entry && <ChangeAndConfirmForm entry={entry} onDone={onClose} />}
    </Modal>
  )
}

function ChangeAndConfirmForm({
  entry,
  onDone,
}: {
  entry: RecurringExpenseOccurrence
  onDone: () => void
}) {
  const { t } = useTranslation()
  const refresh = useRefreshRecurring()
  const schema = useMemo(
    () =>
      z.object({
        gross_amount: z.string().refine((value) => {
          const amount = parseAmount(value)
          return amount !== null && toCents(amount) > 0
        }, t('finance.expenses.form.invalidAmount')),
        date: z.string().min(1, t('validation.required')),
      }),
    [t],
  )
  type FormValues = z.infer<typeof schema>
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      gross_amount: amountInputValue(entry.recurring_expense.gross_amount),
      date: entry.due_date,
    },
  })
  const [formError, setFormError] = useState<string>()
  const confirm = useFinanceRecurringExpenseEntriesConfirmCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (_entry, { data }) => {
        notifications.show({
          color: 'green',
          message: t('finance.recurring.pending.confirmed', {
            name: entry.recurring_expense.name,
            amount: formatMoney(data?.gross_amount ?? entry.recurring_expense.gross_amount),
          }),
        })
        void refresh()
        onDone()
      },
      onError: (error) => {
        const messages = apiErrorMessages(error)
        const fields = Object.entries(messages.fields)
        for (const [field, message] of fields) {
          if (field in form.getValues()) form.setError(field as keyof FormValues, { message })
        }
        setFormError(messages.message ?? (fields.length ? undefined : t('errors.generic')))
      },
    },
  })
  const submit = (values: FormValues) => {
    setFormError(undefined)
    confirm.mutate({
      id: entry.id,
      data: { gross_amount: parseAmount(values.gross_amount)!, date: values.date },
    })
  }
  const { errors } = form.formState

  return (
    <form noValidate onSubmit={form.handleSubmit(submit)}>
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        <Text size="sm">{entry.recurring_expense.name}</Text>
        <TextInput
          label={t('finance.recurring.pending.amount')}
          inputMode="decimal"
          autoComplete="off"
          rightSection="zł"
          required
          data-autofocus
          {...form.register('gross_amount')}
          error={errors.gross_amount?.message}
        />
        <Controller
          control={form.control}
          name="date"
          render={({ field }) => (
            <DatePickerInput
              label={t('finance.recurring.pending.date')}
              valueFormat="DD.MM.YYYY"
              value={field.value || null}
              onChange={(value) => field.onChange(value ?? '')}
              error={errors.date?.message}
              required
            />
          )}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={confirm.isPending}>
            {t('finance.recurring.pending.confirm')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}

/** Asks before skipping, because a skipped entry cannot come back. */
export function SkipEntryModal({ opened, entry, onClose }: Props) {
  const { t } = useTranslation()
  const refresh = useRefreshRecurring()
  const skip = useFinanceRecurringExpenseEntriesSkipCreate({
    mutation: {
      onSuccess: (skipped) => {
        notifications.show({
          color: 'green',
          message: t('finance.recurring.pending.skipped', {
            name: skipped.recurring_expense.name,
            date: formatDay(skipped.due_date),
          }),
        })
        void refresh()
        onClose()
      },
    },
  })

  return (
    <Modal opened={opened} onClose={onClose} title={t('finance.recurring.pending.skipTitle')}>
      <Stack>
        {entry && (
          <Text size="sm">
            {t('finance.recurring.pending.skipText', {
              name: entry.recurring_expense.name,
              date: formatDay(entry.due_date),
            })}
          </Text>
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button
            color="red"
            loading={skip.isPending}
            onClick={() => entry && skip.mutate({ id: entry.id })}
          >
            {t('finance.recurring.pending.skip')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}
