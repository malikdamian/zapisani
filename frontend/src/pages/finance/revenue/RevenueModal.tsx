import { zodResolver } from '@hookform/resolvers/zod'
import {
  Alert,
  Button,
  Chip,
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
import { DatePickerInput, MonthPickerInput } from '@mantine/dates'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useMemo, useState } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../../api/client'
import {
  useFinanceRevenueCreate,
  useFinanceRevenuePartialUpdate,
} from '../../../api/generated/finance/finance'
import {
  PaymentMethodEnum,
  type Revenue,
  type RevenueRequest,
  type RevenueSource,
} from '../../../api/generated/model'
import { formatMoney } from '../../../lib/format'
import { amountInputValue, fromCents, parseAmount, toCents } from '../../../lib/money'
import { useRefreshRevenue } from './queries'
import { sourceOptions } from './revenue'

const PAYMENT_METHODS = ['', ...Object.values(PaymentMethodEnum)] as const

type Props = {
  opened: boolean
  revenue: Revenue | undefined
  sources: readonly RevenueSource[]
  /** The date a new entry starts with. */
  initialDate: string
  readOnly: boolean
  onClose: () => void
}

/** Adds revenue, or shows and edits it. Read-only without manage_finance. */
export function RevenueModal({ opened, revenue, sources, initialDate, readOnly, onClose }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  const title = !revenue
    ? t('finance.revenue.form.newTitle')
    : readOnly
      ? t('finance.revenue.form.detailsTitle')
      : t('finance.revenue.form.editTitle')

  return (
    <Modal opened={opened} onClose={onClose} title={title} size="lg" fullScreen={isPhone}>
      <RevenueForm
        revenue={revenue}
        sources={sources}
        initialDate={initialDate}
        readOnly={readOnly}
        onDone={onClose}
      />
    </Modal>
  )
}

function useSchema() {
  const { t } = useTranslation()
  return useMemo(() => {
    const invalidAmount = t('finance.expenses.form.invalidAmount')
    return z.object({
      source: z.string().min(1, t('validation.required')),
      gross_amount: z.string().refine((value) => {
        const amount = parseAmount(value)
        return amount !== null && toCents(amount) > 0
      }, invalidAmount),
      purchase_cost: z
        .string()
        .refine((value) => !value.trim() || parseAmount(value) !== null, invalidAmount),
      is_whole_month: z.boolean(),
      date: z.string().min(1, t('validation.required')),
      payment_method: z.enum(PAYMENT_METHODS),
      note: z.string().trim(),
    })
  }, [t])
}

type FormValues = z.infer<ReturnType<typeof useSchema>>

function defaultValues(
  revenue: Revenue | undefined,
  sources: readonly RevenueSource[],
  initialDate: string,
): FormValues {
  const firstActive = sources.find((source) => !source.is_archived)
  return {
    source: String(revenue?.source ?? firstActive?.id ?? ''),
    gross_amount: amountInputValue(revenue?.gross_amount),
    purchase_cost: amountInputValue(revenue?.purchase_cost),
    is_whole_month: revenue?.is_whole_month ?? false,
    date: revenue?.date ?? initialDate,
    payment_method: revenue?.payment_method ?? '',
    note: revenue?.note ?? '',
  }
}

function requestData(values: FormValues, tracksPurchaseCost: boolean): RevenueRequest {
  return {
    ...values,
    source: Number(values.source),
    gross_amount: parseAmount(values.gross_amount)!,
    purchase_cost: tracksPurchaseCost ? parseAmount(values.purchase_cost) : null,
    date: values.is_whole_month ? `${values.date.slice(0, 7)}-01` : values.date,
  }
}

/** "Marża: 109,50 zł" while both amounts are valid. */
function marginPreview(gross: string, cost: string): string | null {
  const grossAmount = parseAmount(gross)
  const costAmount = parseAmount(cost)
  if (grossAmount === null || costAmount === null) return null
  const margin = toCents(grossAmount) - toCents(costAmount)
  return formatMoney(margin < 0 ? `-${fromCents(-margin)}` : fromCents(margin))
}

type FormProps = Omit<Props, 'opened' | 'onClose'> & { onDone: () => void }

function RevenueForm({ revenue, sources, initialDate, readOnly, onDone }: FormProps) {
  const { t } = useTranslation()
  const refresh = useRefreshRevenue()
  const schema = useSchema()
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: defaultValues(revenue, sources, initialDate),
  })
  const [formError, setFormError] = useState<string>()
  const mutation = {
    meta: { errorHandledInline: true },
    onSuccess: () => {
      notifications.show({ color: 'green', message: t('finance.revenue.notifications.saved') })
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
  const create = useFinanceRevenueCreate({ mutation })
  const update = useFinanceRevenuePartialUpdate({ mutation })
  const options = useMemo(() => sourceOptions(sources, revenue?.source), [sources, revenue])
  const [sourceId, isWholeMonth, gross, cost] = useWatch({
    control: form.control,
    name: ['source', 'is_whole_month', 'gross_amount', 'purchase_cost'],
  })
  const tracksPurchaseCost =
    sources.find((source) => String(source.id) === sourceId)?.tracks_purchase_cost ?? false
  const margin = tracksPurchaseCost ? marginPreview(gross, cost) : null

  const submit = (values: FormValues) => {
    setFormError(undefined)
    const data = requestData(values, tracksPurchaseCost)
    if (revenue) update.mutate({ id: revenue.id, data })
    else create.mutate({ data })
  }
  const { errors } = form.formState

  return (
    <form noValidate onSubmit={form.handleSubmit(submit)}>
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        <Fieldset disabled={readOnly} variant="unstyled">
          <Stack>
            <Controller
              control={form.control}
              name="source"
              render={({ field }) => (
                <Select
                  label={t('finance.revenue.form.source')}
                  placeholder={t('finance.revenue.form.sourcePlaceholder')}
                  data={options}
                  required
                  allowDeselect={false}
                  value={field.value || null}
                  onChange={(value) => field.onChange(value ?? '')}
                  error={errors.source?.message}
                />
              )}
            />
            <TextInput
              label={t('finance.revenue.form.gross')}
              inputMode="decimal"
              autoComplete="off"
              rightSection="zł"
              required
              data-autofocus
              {...form.register('gross_amount')}
              error={errors.gross_amount?.message}
            />
            {tracksPurchaseCost && (
              <TextInput
                label={t('finance.revenue.form.purchaseCost')}
                description={t('finance.revenue.form.purchaseCostHint')}
                inputMode="decimal"
                autoComplete="off"
                rightSection="zł"
                {...form.register('purchase_cost')}
                error={errors.purchase_cost?.message}
              />
            )}
            {margin && (
              <Text size="sm" c="dimmed">
                {t('finance.revenue.margin', { amount: margin })}
              </Text>
            )}
            <Controller
              control={form.control}
              name="is_whole_month"
              render={({ field }) => (
                <Stack gap={4}>
                  <Text size="sm" fw={500}>
                    {t('finance.revenue.form.period')}
                  </Text>
                  <SegmentedControl
                    fullWidth
                    value={field.value ? 'month' : 'day'}
                    onChange={(value) => field.onChange(value === 'month')}
                    data={[
                      { value: 'day', label: t('finance.revenue.form.day') },
                      { value: 'month', label: t('finance.revenue.form.month') },
                    ]}
                  />
                </Stack>
              )}
            />
            <Controller
              control={form.control}
              name="date"
              render={({ field }) =>
                isWholeMonth ? (
                  <MonthPickerInput
                    label={t('finance.revenue.form.monthLabel')}
                    valueFormat="MMMM YYYY"
                    required
                    value={field.value || null}
                    onChange={(value) => field.onChange(value ?? '')}
                    error={errors.date?.message}
                  />
                ) : (
                  <DatePickerInput
                    label={t('finance.revenue.form.date')}
                    valueFormat="DD.MM.YYYY"
                    required
                    value={field.value || null}
                    onChange={(value) => field.onChange(value ?? '')}
                    error={errors.date?.message}
                  />
                )
              }
            />
            <Controller
              control={form.control}
              name="payment_method"
              render={({ field }) => (
                <Stack gap={4}>
                  <Text size="sm" fw={500}>
                    {t('finance.revenue.form.paymentMethod')}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {t('finance.revenue.form.paymentMethodHint')}
                  </Text>
                  {/* Chips wrap on a phone; no chosen chip means the method was not given. */}
                  <Group gap="xs" role="group" aria-label={t('finance.revenue.form.paymentMethod')}>
                    {Object.values(PaymentMethodEnum).map((method) => (
                      <Chip
                        key={method}
                        checked={field.value === method}
                        onChange={(checked) => field.onChange(checked ? method : '')}
                      >
                        {t(`finance.expenses.paymentMethods.${method}`)}
                      </Chip>
                    ))}
                  </Group>
                </Stack>
              )}
            />
            <Textarea
              label={t('finance.revenue.form.note')}
              autosize
              minRows={2}
              {...form.register('note')}
              error={errors.note?.message}
            />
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
                {revenue ? t('common.save') : t('common.add')}
              </Button>
            </>
          )}
        </Group>
      </Stack>
    </form>
  )
}
