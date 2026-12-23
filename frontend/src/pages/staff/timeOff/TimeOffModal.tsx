import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Button, Group, Modal, Select, Stack, Text, Textarea } from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { useMemo, useState } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../../api/client'
import type { StaffMember } from '../../../api/generated/model'
import { useSchedulingTimeOffCreate } from '../../../api/generated/scheduling/scheduling'
import { fullName } from '../schedule/schedule'
import { useRefreshTimeOff } from './queries'
import { KINDS, startPerson } from './timeOff'

// The length of TimeOff.note.
const NOTE_MAX_LENGTH = 500

type Props = {
  opened: boolean
  /** A new key starts an empty form. */
  formKey: number
  /** Who the user may request time off for. */
  people: StaffMember[]
  /** Filled in at the start, when it is one of ``people``. */
  person?: number
  /** Whether the request waits for approval. */
  needsApproval: boolean
  onClose: () => void
}

/** "Zgłoś wolne": whole days for one person. */
export function TimeOffModal({ opened, formKey, onClose, ...props }: Props) {
  const { t } = useTranslation()
  return (
    <Modal opened={opened} onClose={onClose} title={t('staff.timeOff.request')}>
      <TimeOffForm key={formKey} {...props} onDone={onClose} />
    </Modal>
  )
}

function TimeOffForm({
  people,
  person,
  needsApproval,
  onDone,
}: Pick<Props, 'people' | 'person' | 'needsApproval'> & { onDone: () => void }) {
  const { t } = useTranslation()
  const refresh = useRefreshTimeOff()
  const schema = useMemo(
    () =>
      z.object({
        staff_member: z.string().min(1, t('validation.required')),
        days: z
          .tuple([z.string().nullable(), z.string().nullable()])
          .refine(([first]) => Boolean(first), t('validation.required')),
        kind: z.enum(KINDS),
        note: z
          .string()
          .trim()
          .max(NOTE_MAX_LENGTH, t('validation.maxLength', { max: NOTE_MAX_LENGTH })),
      }),
    [t],
  )
  type FormValues = z.infer<typeof schema>
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      staff_member: String(startPerson(people, person) ?? ''),
      days: [null, null],
      kind: 'vacation',
      note: '',
    },
  })
  const [formError, setFormError] = useState<string>()

  const create = useSchedulingTimeOffCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (row) => {
        const key = row.status === 'approved' ? 'added' : 'requested'
        notifications.show({ color: 'green', message: t(`staff.timeOff.${key}`) })
        void refresh()
        onDone()
      },
      onError: (error) => {
        const messages = apiErrorMessages(error)
        const fields = Object.entries(messages.fields)
        for (const [field, message] of fields) {
          const name = field === 'first_day' || field === 'last_day' ? 'days' : field
          if (name in form.getValues()) form.setError(name as keyof FormValues, { message })
        }
        setFormError(messages.message ?? (fields.length ? undefined : t('errors.generic')))
      },
    },
  })

  const submit = ({ staff_member, days, kind, note }: FormValues) => {
    setFormError(undefined)
    const first = days[0] ?? ''
    create.mutate({
      data: {
        staff_member: Number(staff_member),
        first_day: first,
        // One day can be picked as a range of one click.
        last_day: days[1] ?? first,
        kind,
        note,
      },
    })
  }
  const { errors } = form.formState

  return (
    <form noValidate onSubmit={form.handleSubmit(submit)}>
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        <Controller
          control={form.control}
          name="staff_member"
          render={({ field }) => (
            <Select
              label={t('staff.timeOff.person')}
              data={people.map((item) => ({ value: String(item.id), label: fullName(item) }))}
              value={field.value || null}
              onChange={(value) => field.onChange(value ?? '')}
              readOnly={people.length === 1}
              searchable={people.length > 7}
              error={errors.staff_member?.message}
              required
            />
          )}
        />
        <Controller
          control={form.control}
          name="days"
          render={({ field }) => (
            <DatePickerInput
              type="range"
              allowSingleDateInRange
              label={t('staff.timeOff.days')}
              valueFormat="DD.MM.YYYY"
              value={field.value}
              onChange={field.onChange}
              error={errors.days?.message}
              required
            />
          )}
        />
        <Controller
          control={form.control}
          name="kind"
          render={({ field }) => (
            <Select
              label={t('staff.timeOff.kind')}
              data={KINDS.map((kind) => ({ value: kind, label: t(`staff.timeOff.kinds.${kind}`) }))}
              value={field.value}
              onChange={(value) => value && field.onChange(value)}
              allowDeselect={false}
            />
          )}
        />
        <Textarea
          label={t('staff.timeOff.note')}
          autosize
          minRows={2}
          {...form.register('note')}
          error={errors.note?.message}
        />
        <Text size="sm" c="dimmed">
          {needsApproval ? t('staff.timeOff.needsApproval') : t('staff.timeOff.approvedAtOnce')}
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={create.isPending}>
            {needsApproval ? t('staff.timeOff.send') : t('common.save')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
