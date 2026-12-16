import { zodResolver } from '@hookform/resolvers/zod'
import {
  Alert,
  Button,
  Chip,
  Group,
  Modal,
  Select,
  Stack,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useMemo, useState } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../../api/client'
import {
  useFinanceCashDeskPaymentsCreate,
  useFinanceCashDeskPaymentsPartialUpdate,
} from '../../../api/generated/finance/finance'
import {
  type CashDeskOptions,
  type CashDeskPayment,
  type CashDeskPaymentRequest,
  PaymentMethodEnum,
} from '../../../api/generated/model'
import { useCurrentUser } from '../../../auth/useMe'
import { amountInputValue, parseAmount, toCents } from '../../../lib/money'
import { optionItems } from './cashDesk'
import { useRefreshCashDesk } from './queries'

type Props = {
  opened: boolean
  payment: CashDeskPayment | undefined
  options: CashDeskOptions
  /** The day of a new payment; empty for today. */
  date: string | undefined
  onClose: () => void
}

/** Adds a payment for a service or a sale, or changes one. */
export function PaymentModal({ opened, payment, options, date, onClose }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={
        payment ? t('finance.cashDesk.form.editPayment') : t('finance.cashDesk.form.newPayment')
      }
      fullScreen={isPhone}
    >
      <PaymentForm payment={payment} options={options} date={date} onDone={onClose} />
    </Modal>
  )
}

function useSchema() {
  const { t } = useTranslation()
  return useMemo(
    () =>
      z.object({
        gross_amount: z.string().refine((value) => {
          const amount = parseAmount(value)
          return amount !== null && toCents(amount) > 0
        }, t('finance.expenses.form.invalidAmount')),
        payment_method: z.enum(PaymentMethodEnum),
        source: z.string().min(1, t('validation.required')),
        staff_member: z.string(),
        note: z.string().trim(),
      }),
    [t],
  )
}

type FormValues = z.infer<ReturnType<typeof useSchema>>

function defaultValues(
  payment: CashDeskPayment | undefined,
  options: CashDeskOptions,
  own: number | null,
): FormValues {
  // A new payment is taken by the logged-in person when she is one of the people (UI review F1).
  const ownPerson = own !== null && options.people.some((person) => person.id === own)
  return {
    gross_amount: amountInputValue(payment?.gross_amount),
    payment_method: payment?.payment_method ?? PaymentMethodEnum.cash,
    source: String(payment?.source ?? options.sources[0]?.id ?? ''),
    staff_member: payment
      ? payment.staff_member
        ? String(payment.staff_member)
        : ''
      : ownPerson
        ? String(own)
        : '',
    note: payment?.note ?? '',
  }
}

type FormProps = Omit<Props, 'opened' | 'onClose'> & { onDone: () => void }
type Then = 'close' | 'next'

function PaymentForm({ payment, options, date, onDone }: FormProps) {
  const me = useCurrentUser()
  const { t } = useTranslation()
  const refresh = useRefreshCashDesk()
  const schema = useSchema()
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: defaultValues(payment, options, me.staff_member),
  })
  const [formError, setFormError] = useState<string>()
  const [saving, setSaving] = useState<Then>()
  const inline = { meta: { errorHandledInline: true } }
  const create = useFinanceCashDeskPaymentsCreate({ mutation: inline })
  const update = useFinanceCashDeskPaymentsPartialUpdate({ mutation: inline })
  const sources = useMemo(
    () =>
      optionItems(options.sources, payment && { id: payment.source, name: payment.source_name }),
    [options, payment],
  )
  const people = useMemo(
    () =>
      optionItems(
        options.people,
        payment && { id: payment.staff_member, name: payment.staff_member_name },
      ),
    [options, payment],
  )

  const submit = async (values: FormValues, then: Then) => {
    setFormError(undefined)
    setSaving(then)
    const data: CashDeskPaymentRequest = {
      ...values,
      gross_amount: parseAmount(values.gross_amount)!,
      source: Number(values.source),
      staff_member: values.staff_member ? Number(values.staff_member) : null,
    }
    try {
      if (payment) await update.mutateAsync({ id: payment.id, data })
      else await create.mutateAsync({ data: date ? { ...data, date } : data })
    } catch (error) {
      const messages = apiErrorMessages(error)
      const fields = Object.entries(messages.fields)
      for (const [field, message] of fields) {
        if (field in values) form.setError(field as keyof FormValues, { message })
      }
      setFormError(messages.message ?? (fields.length ? undefined : t('errors.generic')))
      return
    } finally {
      setSaving(undefined)
    }
    notifications.show({ color: 'green', message: t('finance.cashDesk.saved') })
    void refresh()
    if (then === 'close') return onDone()
    // The next payment is often taken by the same person in the same way.
    form.reset({ ...values, gross_amount: '', note: '' })
    form.setFocus('gross_amount')
  }
  const { errors } = form.formState

  return (
    <form noValidate onSubmit={form.handleSubmit((values) => submit(values, 'close'))}>
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        <TextInput
          label={t('finance.cashDesk.form.amount')}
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
          name="payment_method"
          render={({ field }) => (
            <Stack gap={4}>
              <Text size="sm" fw={500}>
                {t('finance.cashDesk.form.paymentMethod')}
              </Text>
              <Chip.Group value={field.value} onChange={field.onChange}>
                <Group gap="xs" role="group" aria-label={t('finance.cashDesk.form.paymentMethod')}>
                  {Object.values(PaymentMethodEnum).map((method) => (
                    <Chip key={method} value={method}>
                      {t(`finance.expenses.paymentMethods.${method}`)}
                    </Chip>
                  ))}
                </Group>
              </Chip.Group>
            </Stack>
          )}
        />
        <Controller
          control={form.control}
          name="source"
          render={({ field }) => (
            <Select
              label={t('finance.cashDesk.form.source')}
              data={sources}
              required
              allowDeselect={false}
              value={field.value || null}
              onChange={(value) => field.onChange(value ?? '')}
              error={errors.source?.message}
            />
          )}
        />
        <Controller
          control={form.control}
          name="staff_member"
          render={({ field }) => (
            <Select
              label={t('finance.cashDesk.form.receivedBy')}
              placeholder={t('finance.cashDesk.form.personPlaceholder')}
              data={people}
              clearable
              searchable
              value={field.value || null}
              onChange={(value) => field.onChange(value ?? '')}
              error={errors.staff_member?.message}
            />
          )}
        />
        <Textarea
          label={t('finance.cashDesk.form.note')}
          placeholder={t('finance.cashDesk.form.notePlaceholder')}
          autosize
          minRows={2}
          {...form.register('note')}
          error={errors.note?.message}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          {!payment && (
            <Button
              variant="outline"
              loading={saving === 'next'}
              disabled={saving === 'close'}
              onClick={form.handleSubmit((values) => submit(values, 'next'))}
            >
              {t('finance.cashDesk.form.addNext')}
            </Button>
          )}
          <Button type="submit" loading={saving === 'close'} disabled={saving === 'next'}>
            {payment ? t('common.save') : t('common.add')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
