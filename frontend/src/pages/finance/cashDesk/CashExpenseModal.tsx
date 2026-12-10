import { zodResolver } from '@hookform/resolvers/zod'
import {
  ActionIcon,
  Alert,
  Button,
  FileButton,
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
import { IconCamera, IconPaperclip, IconX } from '@tabler/icons-react'
import { useMemo, useState } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../../api/client'
import {
  useFinanceCashDeskExpensesAttachmentsCreate,
  useFinanceCashDeskExpensesCreate,
  useFinanceCashDeskExpensesPartialUpdate,
} from '../../../api/generated/finance/finance'
import type {
  CashDeskExpense,
  CashDeskExpenseRequest,
  CashDeskOptions,
} from '../../../api/generated/model'
import { amountInputValue, parseAmount, toCents } from '../../../lib/money'
import { ACCEPTED_FILE_TYPES, fileProblem } from '../expenses/attachments'
import { categoryGroups, optionItems } from './cashDesk'
import { useRefreshCashDesk } from './queries'

type Props = {
  opened: boolean
  expense: CashDeskExpense | undefined
  options: CashDeskOptions
  /** The day of a new expense; empty for today. */
  date: string | undefined
  onClose: () => void
}

/** Adds an expense paid from the cash box (e.g. a courier at the door), or changes one. */
export function CashExpenseModal({ opened, expense, options, date, onClose }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={
        expense ? t('finance.cashDesk.form.editExpense') : t('finance.cashDesk.form.newExpense')
      }
      fullScreen={isPhone}
    >
      <CashExpenseForm expense={expense} options={options} date={date} onDone={onClose} />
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
        category: z.string().min(1, t('validation.required')),
        supplier: z.string().trim().max(200),
        staff_member: z.string(),
        description: z.string().trim(),
      }),
    [t],
  )
}

type FormValues = z.infer<ReturnType<typeof useSchema>>

type FormProps = Omit<Props, 'opened' | 'onClose'> & { onDone: () => void }

function CashExpenseForm({ expense, options, date, onDone }: FormProps) {
  const { t } = useTranslation()
  const refresh = useRefreshCashDesk()
  const schema = useSchema()
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      gross_amount: amountInputValue(expense?.gross_amount),
      category: expense ? String(expense.category) : '',
      supplier: expense?.supplier ?? '',
      staff_member: expense?.staff_member ? String(expense.staff_member) : '',
      description: expense?.description ?? '',
    },
  })
  const [receipt, setReceipt] = useState<File | null>(null)
  const [receiptError, setReceiptError] = useState<string>()
  const [formError, setFormError] = useState<string>()
  const inline = { meta: { errorHandledInline: true } }
  const create = useFinanceCashDeskExpensesCreate({ mutation: inline })
  const update = useFinanceCashDeskExpensesPartialUpdate({ mutation: inline })
  const upload = useFinanceCashDeskExpensesAttachmentsCreate({ mutation: inline })
  const [saving, setSaving] = useState(false)

  const categories = useMemo(() => {
    const groups = categoryGroups(options.categories)
    // An entry keeps a category that is no longer open at the cash desk.
    if (expense && !options.categories.some((item) => item.id === expense.category)) {
      groups.push({
        group: '',
        items: [{ value: String(expense.category), label: expense.category_name }],
      })
    }
    return groups
  }, [options, expense])
  const people = useMemo(
    () =>
      optionItems(
        options.people,
        expense && { id: expense.staff_member, name: expense.staff_member_name },
      ),
    [options, expense],
  )

  const chooseReceipt = (file: File | null) => {
    const problem = file && fileProblem(file)
    setReceiptError(
      problem ? t(`finance.expenses.attachments.${problem}`, { name: file.name }) : undefined,
    )
    setReceipt(problem ? null : file)
  }

  const submit = async (values: FormValues) => {
    setFormError(undefined)
    setSaving(true)
    const data: CashDeskExpenseRequest = {
      ...values,
      gross_amount: parseAmount(values.gross_amount)!,
      category: Number(values.category),
      staff_member: values.staff_member ? Number(values.staff_member) : null,
    }
    try {
      let saved: CashDeskExpense
      try {
        saved = expense
          ? await update.mutateAsync({ id: expense.id, data })
          : await create.mutateAsync({ data: date ? { ...data, date } : data })
      } catch (error) {
        const messages = apiErrorMessages(error)
        const fields = Object.entries(messages.fields)
        for (const [field, message] of fields) {
          if (field in values) form.setError(field as keyof FormValues, { message })
        }
        setFormError(messages.message ?? (fields.length ? undefined : t('errors.generic')))
        return
      }
      if (receipt) {
        try {
          await upload.mutateAsync({ id: saved.id, data: { file: receipt } })
        } catch (error) {
          const messages = apiErrorMessages(error)
          const message = messages.fields.file ?? messages.message ?? t('errors.generic')
          notifications.show({
            color: 'red',
            message: t('finance.cashDesk.form.receiptFailed', { message }),
          })
        }
      }
      notifications.show({ color: 'green', message: t('finance.cashDesk.saved') })
      void refresh()
      onDone()
    } finally {
      setSaving(false)
    }
  }
  const { errors } = form.formState
  const noCategories = options.categories.length === 0 && !expense

  return (
    <form noValidate onSubmit={form.handleSubmit(submit)}>
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        {noCategories && <Alert color="yellow">{t('finance.cashDesk.noCategories')}</Alert>}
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
          name="category"
          render={({ field }) => (
            <Select
              label={t('finance.cashDesk.form.category')}
              data={categories}
              required
              searchable
              allowDeselect={false}
              value={field.value || null}
              onChange={(value) => field.onChange(value ?? '')}
              error={errors.category?.message}
            />
          )}
        />
        <TextInput
          label={t('finance.cashDesk.form.supplier')}
          placeholder={t('finance.cashDesk.form.supplierPlaceholder')}
          autoComplete="off"
          {...form.register('supplier')}
          error={errors.supplier?.message}
        />
        <Controller
          control={form.control}
          name="staff_member"
          render={({ field }) => (
            <Select
              label={t('finance.cashDesk.form.paidBy')}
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
          label={t('finance.cashDesk.form.description')}
          description={t('finance.cashDesk.form.descriptionHint')}
          autosize
          minRows={2}
          {...form.register('description')}
          error={errors.description?.message}
        />
        <Stack gap="xs">
          <Text size="sm" fw={500}>
            {t('finance.cashDesk.form.receipt')}
          </Text>
          {expense && expense.attachment_count > 0 && (
            <Text size="sm" c="dimmed">
              {t('finance.cashDesk.form.receiptAdded')}
            </Text>
          )}
          {receipt ? (
            <Group gap="xs" wrap="nowrap">
              <IconPaperclip size={14} />
              <Text size="sm" truncate>
                {receipt.name}
              </Text>
              <ActionIcon
                variant="subtle"
                color="gray"
                aria-label={t('finance.expenses.attachments.remove', { name: receipt.name })}
                onClick={() => setReceipt(null)}
              >
                <IconX size={16} />
              </ActionIcon>
            </Group>
          ) : (
            <Group gap="xs">
              <FileButton onChange={chooseReceipt} accept="image/*" capture="environment">
                {(props) => (
                  <Button
                    {...props}
                    variant="light"
                    size="xs"
                    leftSection={<IconCamera size={16} />}
                    hiddenFrom="sm"
                  >
                    {t('finance.cashDesk.form.takePhoto')}
                  </Button>
                )}
              </FileButton>
              <FileButton onChange={chooseReceipt} accept={ACCEPTED_FILE_TYPES.join(',')}>
                {(props) => (
                  <Button {...props} variant="light" size="xs">
                    {t('finance.cashDesk.form.chooseFile')}
                  </Button>
                )}
              </FileButton>
            </Group>
          )}
          {receiptError && (
            <Text size="xs" c="red">
              {receiptError}
            </Text>
          )}
        </Stack>
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={saving} disabled={noCategories}>
            {expense ? t('common.save') : t('common.add')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
