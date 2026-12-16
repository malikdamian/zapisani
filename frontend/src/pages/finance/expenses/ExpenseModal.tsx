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
  Textarea,
  TextInput,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useDebouncedValue, useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import dayjs from 'dayjs'
import { useMemo, useState } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../../api/client'
import {
  useFinanceExpenseAttachmentsCreate,
  useFinanceExpenseAttachmentsPartialUpdate,
  useFinanceExpensesCreate,
  useFinanceExpensesFormDefaultsRetrieve,
  useFinanceExpensesPartialUpdate,
  useFinanceExpensesSuppliersList,
} from '../../../api/generated/finance/finance'
import {
  type Expense,
  type ExpenseAttachment,
  type ExpenseFormDefaults,
  type ExpenseGroup,
  type ExpenseRequest,
  PaymentMethodEnum,
} from '../../../api/generated/model'
import { APP_TIME_ZONE, formatDateTime, formatMoney, formatPersonName } from '../../../lib/format'
import { amountInputValue, parseAmount, toCents } from '../../../lib/money'
import { fileProblem } from './attachments'
import { AttachmentsField, type PendingFile } from './AttachmentsField'
import { categoryFormOptions, withRecent } from './categories'
import { useRefreshExpenses } from './queries'
import { isCalculatedRate, netFromGross, type VatRate, vatAmount } from './vat'

const VAT_RATES = ['', '23', '8', 'other'] as const satisfies readonly VatRate[]
const PAYMENT_METHODS = Object.values(PaymentMethodEnum)
const SUPPLIER_MAX_LENGTH = 200

type Props = {
  opened: boolean
  expense: Expense | undefined
  groups: readonly ExpenseGroup[]
  readOnly: boolean
  onClose: () => void
}

/** Adds an expense, or shows and edits ``expense``. Read-only for people without manage_finance. */
export function ExpenseModal({ opened, expense, groups, readOnly, onClose }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  const title = expense ? t('finance.expenses.form.editTitle') : t('finance.expenses.form.newTitle')
  // Loaded with the page, so the form usually has it when it opens.
  const defaults = useFinanceExpensesFormDefaultsRetrieve({
    query: { enabled: !readOnly, staleTime: 60_000 },
  })

  return (
    <Modal opened={opened} onClose={onClose} title={title} size="lg" fullScreen={isPhone}>
      <ExpenseForm
        expense={expense}
        groups={groups}
        defaults={defaults.data}
        readOnly={readOnly}
        onDone={onClose}
      />
    </Modal>
  )
}

function useSchema() {
  const { t } = useTranslation()
  return useMemo(() => {
    const amount = (text: string) => parseAmount(text) !== null
    return z
      .object({
        date: z.string().min(1, t('validation.required')),
        gross_amount: z
          .string()
          .refine(
            (text) => amount(text) && toCents(parseAmount(text)!) > 0,
            t('finance.expenses.form.invalidAmount'),
          ),
        vat_rate: z.enum(VAT_RATES),
        net_amount: z.string(),
        category: z.string().min(1, t('validation.required')),
        supplier: z
          .string()
          .trim()
          .max(SUPPLIER_MAX_LENGTH, t('validation.maxLength', { max: SUPPLIER_MAX_LENGTH })),
        payment_method: z.enum(PAYMENT_METHODS),
        description: z.string(),
      })
      .superRefine((values, context) => {
        if (!values.vat_rate) return
        const gross = parseAmount(values.gross_amount)
        const net = parseAmount(values.net_amount)
        if (net === null) {
          context.addIssue({
            code: 'custom',
            path: ['net_amount'],
            message: t('finance.expenses.form.invalidAmount'),
          })
        } else if (gross !== null && toCents(net) > toCents(gross)) {
          context.addIssue({
            code: 'custom',
            path: ['net_amount'],
            message: t('finance.expenses.form.netAboveGross'),
          })
        }
      })
  }, [t])
}

type FormValues = z.infer<ReturnType<typeof useSchema>>

function defaultValues(expense: Expense | undefined, vatRate: VatRate = ''): FormValues {
  return {
    date: expense?.date ?? dayjs().tz(APP_TIME_ZONE).format('YYYY-MM-DD'),
    gross_amount: amountInputValue(expense?.gross_amount),
    vat_rate: expense?.vat_rate ?? vatRate,
    net_amount: amountInputValue(expense?.net_amount),
    category: expense ? String(expense.category) : '',
    supplier: expense?.supplier ?? '',
    payment_method: expense?.payment_method ?? 'card',
    description: expense?.description ?? '',
  }
}

function requestData(values: FormValues): ExpenseRequest {
  return {
    date: values.date,
    gross_amount: parseAmount(values.gross_amount)!,
    vat_rate: values.vat_rate,
    net_amount: values.vat_rate ? parseAmount(values.net_amount) : null,
    category: Number(values.category),
    supplier: values.supplier.trim(),
    payment_method: values.payment_method,
    description: values.description.trim(),
  }
}

type FormProps = {
  expense: Expense | undefined
  groups: readonly ExpenseGroup[]
  defaults: ExpenseFormDefaults | undefined
  readOnly: boolean
  onDone: () => void
}

/** "Dodaj" closes the form; "Dodaj i następny" keeps it open for the next receipt. */
type Then = 'close' | 'next'

function ExpenseForm({ expense, groups, defaults, readOnly, onDone }: FormProps) {
  const { t } = useTranslation()
  const refresh = useRefreshExpenses()
  const schema = useSchema()
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: defaultValues(expense, defaults?.vat_rate),
  })
  // Set once the expense is saved, so a failed upload can be retried without a second expense.
  const [saved, setSaved] = useState(expense)
  const [pending, setPending] = useState<PendingFile[]>([])
  const [rejected, setRejected] = useState<string[]>([])
  const [formError, setFormError] = useState<string>()
  const [saving, setSaving] = useState<Then>()

  const inline = { meta: { errorHandledInline: true } }
  const create = useFinanceExpensesCreate({ mutation: inline })
  const update = useFinanceExpensesPartialUpdate({ mutation: inline })
  const upload = useFinanceExpenseAttachmentsCreate({ mutation: inline })
  const removeAttachment = useFinanceExpenseAttachmentsPartialUpdate({
    mutation: {
      onSuccess: (attachment) => {
        notifications.show({
          color: 'green',
          message: t('finance.expenses.attachments.removed', { name: attachment.name }),
        })
        setSaved(
          (current) =>
            current && {
              ...current,
              attachments: current.attachments.filter((item) => item.id !== attachment.id),
            },
        )
        void refresh()
      },
    },
  })

  const recentLabel = t('finance.expenses.form.recentCategories')
  const categoryOptions = useMemo(
    () =>
      withRecent(
        categoryFormOptions(groups, expense?.category),
        defaults?.recent_categories ?? [],
        recentLabel,
      ),
    [groups, expense?.category, defaults?.recent_categories, recentLabel],
  )
  const [vatRate, grossText, netText, supplier] = useWatch({
    control: form.control,
    name: ['vat_rate', 'gross_amount', 'net_amount', 'supplier'],
  })
  const [supplierSearch] = useDebouncedValue(supplier.trim(), 250)
  const suppliers = useFinanceExpensesSuppliersList(
    { search: supplierSearch || undefined },
    { query: { enabled: !readOnly, staleTime: 60_000 } },
  )

  const recalculateNet = () => {
    const { gross_amount, vat_rate } = form.getValues()
    const gross = parseAmount(gross_amount)
    if (gross === null || !isCalculatedRate(vat_rate)) return
    form.setValue('net_amount', amountInputValue(netFromGross(gross, vat_rate)), {
      shouldValidate: form.formState.isSubmitted,
    })
  }

  // A known supplier fills in what was used last time, so a repeated expense takes seconds.
  const applySupplier = (name: string) => {
    const suggestion = suppliers.data?.find((item) => item.name === name)
    if (!suggestion || saved) return
    const category = String(suggestion.category)
    if (categoryOptions.some((group) => group.items.some((item) => item.value === category))) {
      form.setValue('category', category, { shouldValidate: form.formState.isSubmitted })
    }
    form.setValue('payment_method', suggestion.payment_method)
    form.setValue('vat_rate', suggestion.vat_rate)
    recalculateNet()
  }

  const startNext = (values: FormValues) => {
    form.reset({
      ...defaultValues(undefined, values.vat_rate),
      date: values.date,
      supplier: values.supplier,
      category: values.category,
      payment_method: values.payment_method,
    })
    setSaved(undefined)
    setPending([])
    setRejected([])
    form.setFocus('gross_amount')
  }

  const addFiles = (files: File[]) => {
    const problems: string[] = []
    const accepted: PendingFile[] = []
    for (const file of files) {
      const problem = fileProblem(file)
      if (problem) problems.push(t(`finance.expenses.attachments.${problem}`, { name: file.name }))
      else accepted.push({ key: `${Date.now()}-${Math.random()}`, file })
    }
    setRejected(problems)
    setPending((current) => [...current, ...accepted])
  }

  const submit = async (values: FormValues, then: Then) => {
    setFormError(undefined)
    setSaving(then)
    try {
      const data = requestData(values)
      let current: Expense
      try {
        current = saved
          ? await update.mutateAsync({ id: saved.id, data })
          : await create.mutateAsync({ data })
      } catch (error) {
        const messages = apiErrorMessages(error)
        const fields = Object.entries(messages.fields)
        for (const [field, message] of fields) {
          if (field in values) form.setError(field as keyof FormValues, { message })
        }
        setFormError(messages.message ?? (fields.length ? undefined : t('errors.generic')))
        return
      }

      const failed: PendingFile[] = []
      const uploaded: ExpenseAttachment[] = []
      for (const item of pending) {
        try {
          uploaded.push(
            await upload.mutateAsync({ data: { expense: current.id, file: item.file } }),
          )
        } catch (error) {
          const messages = apiErrorMessages(error)
          failed.push({
            ...item,
            error: messages.fields.file ?? messages.message ?? t('errors.generic'),
          })
        }
      }
      setSaved({ ...current, attachments: [...current.attachments, ...uploaded] })
      setPending(failed)
      void refresh()
      if (failed.length > 0) {
        setFormError(t('finance.expenses.attachments.uploadFailed'))
        return
      }
      notifications.show({ color: 'green', message: t('finance.expenses.notifications.saved') })
      if (then === 'next') startNext(values)
      else onDone()
    } finally {
      setSaving(undefined)
    }
  }

  const gross = parseAmount(grossText)
  const net = parseAmount(netText)
  const { errors } = form.formState

  return (
    <form noValidate onSubmit={form.handleSubmit((values) => submit(values, 'close'))}>
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        <Fieldset disabled={readOnly} variant="unstyled">
          <Stack>
            <Group grow align="flex-start">
              <Controller
                control={form.control}
                name="date"
                render={({ field }) => (
                  <DatePickerInput
                    label={t('finance.expenses.form.date')}
                    valueFormat="DD.MM.YYYY"
                    value={field.value || null}
                    onChange={(value) => field.onChange(value ?? '')}
                    error={errors.date?.message}
                    required
                  />
                )}
              />
              <TextInput
                label={t('finance.expenses.form.gross')}
                inputMode="decimal"
                autoComplete="off"
                rightSection="zł"
                data-autofocus
                required
                {...form.register('gross_amount', { onChange: recalculateNet })}
                error={errors.gross_amount?.message}
              />
            </Group>

            {/* Right under the amount: a known supplier fills in the fields below it. */}
            <Controller
              control={form.control}
              name="supplier"
              render={({ field }) => (
                <Autocomplete
                  label={t('finance.expenses.form.supplier')}
                  placeholder={t('finance.expenses.form.supplierPlaceholder')}
                  data={suppliers.data?.map((item) => item.name) ?? []}
                  value={field.value}
                  onChange={field.onChange}
                  onOptionSubmit={applySupplier}
                  error={errors.supplier?.message}
                />
              )}
            />
            <Controller
              control={form.control}
              name="category"
              render={({ field }) => (
                <Select
                  label={t('finance.expenses.form.category')}
                  placeholder={t('finance.expenses.form.categoryPlaceholder')}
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
              name="vat_rate"
              render={({ field }) => (
                <Stack gap={4}>
                  <Text size="sm" fw={500}>
                    {t('finance.expenses.form.vatRate')}
                  </Text>
                  <SegmentedControl
                    fullWidth
                    value={field.value}
                    onChange={(value) => {
                      field.onChange(value)
                      recalculateNet()
                    }}
                    data={VAT_RATES.map((rate) => ({
                      value: rate,
                      label: t(`finance.expenses.vatRates.${rate || 'none'}`),
                    }))}
                  />
                </Stack>
              )}
            />
            {vatRate && (
              <TextInput
                label={t('finance.expenses.form.net')}
                description={
                  isCalculatedRate(vatRate) && !readOnly
                    ? t('finance.expenses.form.netHint')
                    : undefined
                }
                inputMode="decimal"
                autoComplete="off"
                rightSection="zł"
                required
                {...form.register('net_amount')}
                error={errors.net_amount?.message}
                inputWrapperOrder={['label', 'input', 'description', 'error']}
              />
            )}
            {vatRate && gross && net && toCents(net) <= toCents(gross) && (
              <Text size="sm" c="dimmed" mt={-8}>
                {t('finance.expenses.form.vat', { amount: formatMoney(vatAmount(gross, net)) })}
              </Text>
            )}
            <Controller
              control={form.control}
              name="payment_method"
              render={({ field }) => (
                <Stack gap={4}>
                  <Text size="sm" fw={500}>
                    {t('finance.expenses.form.paymentMethod')}
                  </Text>
                  <SegmentedControl
                    fullWidth
                    value={field.value}
                    onChange={field.onChange}
                    data={PAYMENT_METHODS.map((method) => ({
                      value: method,
                      label: t(`finance.expenses.paymentMethods.${method}`),
                    }))}
                  />
                </Stack>
              )}
            />
            <Textarea
              label={t('finance.expenses.form.description')}
              autosize
              minRows={2}
              {...form.register('description')}
              error={errors.description?.message}
            />
          </Stack>
        </Fieldset>

        <AttachmentsField
          saved={saved?.attachments ?? []}
          pending={pending}
          readOnly={readOnly}
          onAdd={addFiles}
          onRemovePending={(key) =>
            setPending((current) => current.filter((item) => item.key !== key))
          }
          onRemoveSaved={(attachment) =>
            removeAttachment.mutate({ id: attachment.id, data: { is_archived: true } })
          }
        />
        {rejected.map((message) => (
          <Text key={message} size="sm" c="red">
            {message}
          </Text>
        ))}

        {saved?.created_by && (
          <Text size="xs" c="dimmed">
            {t('finance.expenses.form.addedBy', {
              date: formatDateTime(saved.created_at),
              person: formatPersonName(saved.created_by),
            })}
          </Text>
        )}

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
              {!expense && (
                <Button
                  variant="outline"
                  loading={saving === 'next'}
                  disabled={saving === 'close'}
                  onClick={form.handleSubmit((values) => submit(values, 'next'))}
                >
                  {t('finance.expenses.form.addNext')}
                </Button>
              )}
              <Button type="submit" loading={saving === 'close'} disabled={saving === 'next'}>
                {expense ? t('common.save') : t('common.add')}
              </Button>
            </>
          )}
        </Group>
      </Stack>
    </form>
  )
}
