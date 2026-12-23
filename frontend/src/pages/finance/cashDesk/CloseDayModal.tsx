import { zodResolver } from '@hookform/resolvers/zod'
import {
  Alert,
  Anchor,
  Button,
  Group,
  Modal,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconAlertTriangle } from '@tabler/icons-react'
import { useMemo, useState } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { z } from 'zod'

import { apiErrorMessages } from '../../../api/client'
import { useFinanceCashDeskClosesCreate } from '../../../api/generated/finance/finance'
import type {
  CashDayCloseRequest,
  CashDeskDay,
  CashDeskOptions,
} from '../../../api/generated/model'
import { formatMoney } from '../../../lib/format'
import { closesVisits } from '../../../auth/access'
import { useCurrentUser } from '../../../auth/useMe'
import { amountInputValue, parseAmount } from '../../../lib/money'
import {
  apiCents,
  closePreview,
  differenceColor,
  openVisitTexts,
  optionItems,
  typedCents,
} from './cashDesk'
import { Figure } from './Figure'
import { useRefreshCashDesk } from './queries'

type Props = {
  opened: boolean
  day: CashDeskDay
  options: CashDeskOptions
  /** The day to close; empty for today. */
  date: string | undefined
  onClose: () => void
}

/** Counts the cash box at the end of the day and says how much stays for the next day. */
export function CloseDayModal({ opened, day, options, date, onClose }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={t('finance.cashDesk.close.title')}
      fullScreen={isPhone}
    >
      <CloseDayForm day={day} options={options} date={date} onDone={onClose} />
    </Modal>
  )
}

function useSchema(needsOpening: boolean) {
  const { t } = useTranslation()
  return useMemo(() => {
    const amount = z
      .string()
      .refine((value) => typedCents(value) !== null, t('finance.expenses.form.invalidAmount'))
    return z
      .object({
        opening_cash: needsOpening ? amount : z.string(),
        counted_cash: amount,
        left_cash: amount,
        staff_member: z.string(),
        note: z.string().trim(),
      })
      .refine(
        (values) => (typedCents(values.left_cash) ?? 0) <= (typedCents(values.counted_cash) ?? 0),
        { path: ['left_cash'], message: t('finance.cashDesk.close.leftTooMuch') },
      )
  }, [needsOpening, t])
}

type FormValues = z.infer<ReturnType<typeof useSchema>>

type FormProps = Omit<Props, 'opened' | 'onClose'> & { onDone: () => void }

function CloseDayForm({ day, options, date, onDone }: FormProps) {
  const me = useCurrentUser()
  // The logged-in person closes the day, when she is one of the people (UI review F1).
  const own = options.people.find((person) => person.id === me.staff_member)
  const { t } = useTranslation()
  const refresh = useRefreshCashDesk()
  const needsOpening = day.opening_cash_editable
  const openVisits = openVisitTexts(t, day)
  const schema = useSchema(needsOpening)
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      // Kept from before the day was reopened.
      opening_cash: needsOpening ? amountInputValue(day.opening_cash) : '',
      counted_cash: '',
      left_cash: '',
      staff_member: own ? String(own.id) : '',
      note: '',
    },
  })
  const [formError, setFormError] = useState<string>()
  const create = useFinanceCashDeskClosesCreate({
    mutation: { meta: { errorHandledInline: true } },
  })
  const people = useMemo(() => optionItems(options.people), [options])
  const [opening, counted, left] = useWatch({
    control: form.control,
    name: ['opening_cash', 'counted_cash', 'left_cash'],
  })
  const preview = closePreview({
    opening: needsOpening ? typedCents(opening) : apiCents(day.opening_cash ?? '0'),
    cashChange: day.cash_change,
    counted,
    left,
  })

  const submit = async (values: FormValues) => {
    setFormError(undefined)
    const data: CashDayCloseRequest = {
      counted_cash: parseAmount(values.counted_cash)!,
      left_cash: parseAmount(values.left_cash)!,
      staff_member: values.staff_member ? Number(values.staff_member) : null,
      note: values.note,
      ...(needsOpening && { opening_cash: parseAmount(values.opening_cash)! }),
      ...(date && { date }),
    }
    try {
      await create.mutateAsync({ data })
    } catch (error) {
      const messages = apiErrorMessages(error)
      const fields = Object.entries(messages.fields)
      for (const [field, message] of fields) {
        if (field in values) form.setError(field as keyof FormValues, { message })
      }
      setFormError(messages.message ?? (fields.length ? undefined : t('errors.generic')))
      return
    }
    notifications.show({ color: 'green', message: t('finance.cashDesk.close.closed') })
    void refresh()
    onDone()
  }
  const { errors, isSubmitting } = form.formState
  const amountField = { inputMode: 'decimal' as const, autoComplete: 'off', rightSection: 'zł' }

  return (
    <form noValidate onSubmit={form.handleSubmit(submit)}>
      <Stack>
        {openVisits.length > 0 && (
          <Alert color="orange" variant="light" icon={<IconAlertTriangle size={16} />}>
            {openVisits.map((text) => (
              <Text key={text} size="sm">
                {text}
              </Text>
            ))}
            {day.visits_to_close > 0 && closesVisits(me) && (
              <Anchor component={Link} to="/calendar/to-close" size="sm" fw={600}>
                {t('finance.cashDesk.close.showVisits')}
              </Anchor>
            )}
          </Alert>
        )}
        {formError && <Alert color="red">{formError}</Alert>}
        {needsOpening ? (
          <TextInput
            label={t('finance.cashDesk.close.openingCash')}
            description={t('finance.cashDesk.close.openingCashHint')}
            required
            data-autofocus
            {...amountField}
            {...form.register('opening_cash')}
            error={errors.opening_cash?.message}
          />
        ) : (
          <Text size="sm">
            {t('finance.cashDesk.close.openingKnown', {
              amount: formatMoney(day.opening_cash ?? '0'),
            })}
          </Text>
        )}
        <TextInput
          label={t('finance.cashDesk.close.countedCash')}
          description={t('finance.cashDesk.close.countedCashHint')}
          required
          data-autofocus={!needsOpening || undefined}
          {...amountField}
          {...form.register('counted_cash')}
          error={errors.counted_cash?.message}
        />
        <TextInput
          label={t('finance.cashDesk.close.leftCash')}
          description={t('finance.cashDesk.close.leftCashHint')}
          required
          {...amountField}
          {...form.register('left_cash')}
          error={errors.left_cash?.message}
        />
        <Preview {...preview} />
        <Controller
          control={form.control}
          name="staff_member"
          render={({ field }) => (
            <Select
              label={t('finance.cashDesk.close.closedBy')}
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
          placeholder={t('finance.cashDesk.close.notePlaceholder')}
          autosize
          minRows={2}
          {...form.register('note')}
          error={errors.note?.message}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={isSubmitting}>
            {t('finance.cashDesk.close.submit')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}

function Preview({
  expected,
  difference,
  takenOut,
}: {
  expected: number | null
  difference: number | null
  takenOut: number | null
}) {
  const { t } = useTranslation()
  const money = (cents: number | null, signed = false) =>
    cents === null ? '–' : formatMoney(cents / 100, { signed })
  return (
    <Paper withBorder radius="md" p="sm" bg="var(--mantine-color-default-hover)">
      <SimpleGrid cols={3} spacing="xs">
        <Figure label={t('finance.cashDesk.close.expectedCash')} value={money(expected)} />
        <Figure
          label={t('finance.cashDesk.close.difference')}
          value={money(difference, true)}
          color={differenceColor(difference)}
        />
        <Figure label={t('finance.cashDesk.close.takenOut')} value={money(takenOut)} />
      </SimpleGrid>
    </Paper>
  )
}
