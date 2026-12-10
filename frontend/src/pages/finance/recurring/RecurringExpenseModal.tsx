import { zodResolver } from '@hookform/resolvers/zod'
import {
  Alert,
  Autocomplete,
  Button,
  Fieldset,
  Group,
  Modal,
  SegmentedControl,
  Select,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useDebouncedValue, useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useMemo, useState } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../../api/client'
import {
  useFinanceExpensesSuppliersList,
  useFinanceRecurringExpensesCreate,
  useFinanceRecurringExpensesPartialUpdate,
} from '../../../api/generated/finance/finance'
import {
  type ExpenseGroup,
  FrequencyEnum,
  PastMonthsEnum,
  PaymentMethodEnum,
  type RecurringExpense,
  type RecurringExpenseRequest,
} from '../../../api/generated/model'
import { amountInputValue, parseAmount, toCents } from '../../../lib/money'
import { categoryFormOptions } from '../expenses/categories'
import { useRefreshRecurring } from './queries'
import { pastPayments, today } from './schedule'

// Another rate is set on the expense itself (the API refuses it here).
const VAT_RATES = ['', '23', '8'] as const
const PAYMENT_METHODS = Object.values(PaymentMethodEnum)
const FREQUENCIES = Object.values(FrequencyEnum)
const PAST_MONTHS = [PastMonthsEnum.skipped, PastMonthsEnum.pending] as const
const TEXT_MAX_LENGTH = 200

type Props = {
  opened: boolean
  recurring: RecurringExpense | undefined
  groups: readonly ExpenseGroup[]
  readOnly: boolean
  onClose: () => void
}

/** Adds a recurring expense, or shows and edits one. Read-only without manage_finance. */
export function RecurringExpenseModal({ opened, recurring, groups, readOnly, onClose }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  const title = !recurring
    ? t('finance.recurring.form.newTitle')
    : readOnly
      ? t('finance.recurring.form.detailsTitle')
      : t('finance.recurring.form.editTitle')

  return (
    <Modal opened={opened} onClose={onClose} title={title} size="lg" fullScreen={isPhone}>
      <RecurringExpenseForm
        recurring={recurring}
        groups={groups}
        readOnly={readOnly}
        onDone={onClose}
      />
    </Modal>
  )
}

function useSchema() {
  const { t } = useTranslation()
  return useMemo(() => {
    const text = z
      .string()
      .trim()
      .max(TEXT_MAX_LENGTH, t('validation.maxLength', { max: TEXT_MAX_LENGTH }))
    return z
      .object({
        name: text.min(1, t('validation.required')),
        gross_amount: z.string().refine((value) => {
          const amount = parseAmount(value)
          return amount !== null && toCents(amount) > 0
        }, t('finance.expenses.form.invalidAmount')),
        vat_rate: z.enum(VAT_RATES),
        category: z.string().min(1, t('validation.required')),
        supplier: text,
        payment_method: z.enum(PAYMENT_METHODS),
        frequency: z.enum(FREQUENCIES),
        first_due_date: z.string().min(1, t('validation.required')),
        end_date: z.string(),
        past_months: z.enum(PAST_MONTHS),
      })
      .refine((values) => !values.end_date || values.end_date >= values.first_due_date, {
        path: ['end_date'],
        message: t('finance.recurring.form.endBeforeStart'),
      })
  }, [t])
}

type FormValues = z.infer<ReturnType<typeof useSchema>>

function defaultValues(recurring: RecurringExpense | undefined): FormValues {
  const rate = recurring?.vat_rate
  return {
    name: recurring?.name ?? '',
    gross_amount: amountInputValue(recurring?.gross_amount),
    vat_rate: rate === '23' || rate === '8' ? rate : '',
    category: recurring ? String(recurring.category) : '',
    supplier: recurring?.supplier ?? '',
    payment_method: recurring?.payment_method ?? 'transfer',
    frequency: recurring?.frequency ?? 'monthly',
    first_due_date: recurring?.first_due_date ?? '',
    end_date: recurring?.end_date ?? '',
    // Payments of past months were usually paid and entered already.
    past_months: 'skipped',
  }
}

function requestData(values: FormValues): RecurringExpenseRequest {
  return {
    ...values,
    name: values.name.trim(),
    supplier: values.supplier.trim(),
    gross_amount: parseAmount(values.gross_amount)!,
    category: Number(values.category),
    end_date: values.end_date || null,
  }
}

type FormProps = Omit<Props, 'opened' | 'onClose'> & { onDone: () => void }

function RecurringExpenseForm({ recurring, groups, readOnly, onDone }: FormProps) {
  const { t } = useTranslation()
  const refresh = useRefreshRecurring()
  const schema = useSchema()
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: defaultValues(recurring),
  })
  const [formError, setFormError] = useState<string>()
  const mutation = {
    meta: { errorHandledInline: true },
    onSuccess: () => {
      notifications.show({ color: 'green', message: t('finance.recurring.notifications.saved') })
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
  const create = useFinanceRecurringExpensesCreate({ mutation })
  const update = useFinanceRecurringExpensesPartialUpdate({ mutation })
  const categoryOptions = useMemo(
    () => categoryFormOptions(groups, recurring?.category),
    [groups, recurring?.category],
  )
  const [supplier, firstDueDate, frequency, endDate] = useWatch({
    control: form.control,
    name: ['supplier', 'first_due_date', 'frequency', 'end_date'],
  })
  const pastCount = recurring
    ? 0
    : pastPayments({ frequency, first_due_date: firstDueDate, end_date: endDate })
  const [supplierSearch] = useDebouncedValue(supplier.trim(), 250)
  const suppliers = useFinanceExpensesSuppliersList(
    { search: supplierSearch || undefined },
    { query: { enabled: !readOnly, staleTime: 60_000 } },
  )

  const submit = (values: FormValues) => {
    setFormError(undefined)
    const { past_months, ...data } = requestData(values)
    if (recurring) update.mutate({ id: recurring.id, data })
    else create.mutate({ data: { ...data, past_months } })
  }
  const { errors } = form.formState
  const segmented = (
    name: 'vat_rate' | 'payment_method' | 'frequency' | 'past_months',
    label: string,
    data: { value: string; label: string }[],
  ) => (
    <Controller
      control={form.control}
      name={name}
      render={({ field }) => (
        <Stack gap={4}>
          <Text size="sm" fw={500}>
            {label}
          </Text>
          <SegmentedControl fullWidth value={field.value} onChange={field.onChange} data={data} />
        </Stack>
      )}
    />
  )

  return (
    <form noValidate onSubmit={form.handleSubmit(submit)}>
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        <Fieldset disabled={readOnly} variant="unstyled">
          <Stack>
            <TextInput
              label={t('finance.recurring.form.name')}
              placeholder={t('finance.recurring.form.namePlaceholder')}
              required
              data-autofocus
              autoComplete="off"
              {...form.register('name')}
              error={errors.name?.message}
            />
            <TextInput
              label={t('finance.recurring.form.gross')}
              inputMode="decimal"
              autoComplete="off"
              rightSection="zł"
              required
              {...form.register('gross_amount')}
              error={errors.gross_amount?.message}
            />
            {segmented(
              'vat_rate',
              t('finance.recurring.form.vatRate'),
              VAT_RATES.map((rate) => ({
                value: rate,
                label: t(`finance.expenses.vatRates.${rate || 'none'}`),
              })),
            )}
            <Controller
              control={form.control}
              name="category"
              render={({ field }) => (
                <Select
                  label={t('finance.recurring.form.category')}
                  placeholder={t('finance.recurring.form.categoryPlaceholder')}
                  data={categoryOptions}
                  searchable
                  required
                  value={field.value || null}
                  onChange={(value) => field.onChange(value ?? '')}
                  error={errors.category?.message}
                />
              )}
            />
            <Controller
              control={form.control}
              name="supplier"
              render={({ field }) => (
                <Autocomplete
                  label={t('finance.recurring.form.supplier')}
                  data={(suppliers.data ?? []).map((item) => item.name)}
                  value={field.value}
                  onChange={field.onChange}
                  error={errors.supplier?.message}
                />
              )}
            />
            {segmented(
              'payment_method',
              t('finance.recurring.form.paymentMethod'),
              PAYMENT_METHODS.map((method) => ({
                value: method,
                label: t(`finance.expenses.paymentMethods.${method}`),
              })),
            )}
            {segmented(
              'frequency',
              t('finance.recurring.form.frequency'),
              FREQUENCIES.map((frequency) => ({
                value: frequency,
                label: t(`finance.recurring.frequencies.${frequency}`),
              })),
            )}
            <Group grow align="flex-start">
              <Controller
                control={form.control}
                name="first_due_date"
                render={({ field }) => (
                  <DatePickerInput
                    label={t('finance.recurring.form.firstDueDate')}
                    description={t('finance.recurring.form.firstDueDateHint')}
                    valueFormat="DD.MM.YYYY"
                    value={field.value || null}
                    onChange={(value) => field.onChange(value ?? '')}
                    error={errors.first_due_date?.message}
                    required
                  />
                )}
              />
              <Controller
                control={form.control}
                name="end_date"
                render={({ field }) => (
                  <DatePickerInput
                    label={t('finance.recurring.form.endDate')}
                    description={t('finance.recurring.form.endDateHint')}
                    valueFormat="DD.MM.YYYY"
                    clearable
                    value={field.value || null}
                    onChange={(value) => field.onChange(value ?? '')}
                    error={errors.end_date?.message}
                  />
                )}
              />
            </Group>
            {pastCount > 0 ? (
              <Stack gap={4}>
                {segmented(
                  'past_months',
                  t('finance.recurring.form.pastMonths', { count: pastCount }),
                  PAST_MONTHS.map((choice) => ({
                    value: choice,
                    label: t(`finance.recurring.form.pastMonthsChoice.${choice}`),
                  })),
                )}
                <Text size="xs" c="dimmed">
                  {t('finance.recurring.form.pastMonthsHint')}
                </Text>
              </Stack>
            ) : (
              !recurring &&
              firstDueDate &&
              firstDueDate < today() && (
                <Alert color="blue" variant="light">
                  {t('finance.recurring.form.dueHint')}
                </Alert>
              )
            )}
          </Stack>
        </Fieldset>
        <Group justify="flex-end">
          {readOnly ? (
            <Button variant="default" onClick={onDone}>
              {t('common.close')}
            </Button>
          ) : (
            <>
              <Button variant="default" onClick={onDone}>
                {t('common.cancel')}
              </Button>
              <Button type="submit" loading={create.isPending || update.isPending}>
                {recurring ? t('common.save') : t('common.add')}
              </Button>
            </>
          )}
        </Group>
      </Stack>
    </form>
  )
}
