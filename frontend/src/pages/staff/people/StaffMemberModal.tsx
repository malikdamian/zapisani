import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Button, Group, Modal, Select, Stack, TextInput } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMemo, useState } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../../api/client'
import type { Membership, StaffMember } from '../../../api/generated/model'
import {
  useStaffMembersCreate,
  useStaffMembersPartialUpdate,
} from '../../../api/generated/staff/staff'
import { accountOptions } from './accounts'
import { useRefreshStaff } from './queries'

// The length of the name columns of StaffMember.
const NAME_MAX_LENGTH = 100

type Props = {
  opened: boolean
  person: StaffMember | undefined
  people: readonly StaffMember[]
  accounts: readonly Membership[]
  onClose: () => void
}

/** Adds a person, or edits ``person``. */
export function StaffMemberModal({ opened, person, people, accounts, onClose }: Props) {
  const { t } = useTranslation()
  const title = person ? t('staff.people.form.editTitle') : t('staff.people.form.newTitle')

  return (
    <Modal opened={opened} onClose={onClose} title={title}>
      <StaffMemberForm person={person} people={people} accounts={accounts} onDone={onClose} />
    </Modal>
  )
}

type FormProps = Omit<Props, 'opened' | 'onClose'> & { onDone: () => void }

function StaffMemberForm({ person, people, accounts, onDone }: FormProps) {
  const { t } = useTranslation()
  const refresh = useRefreshStaff()
  const schema = useMemo(() => {
    const name = z
      .string()
      .trim()
      .max(NAME_MAX_LENGTH, t('validation.maxLength', { max: NAME_MAX_LENGTH }))
    return z.object({
      first_name: name.min(1, t('validation.required')),
      last_name: name,
      membership: z.string().nullable(),
    })
  }, [t])
  type FormValues = z.infer<typeof schema>
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      first_name: person?.first_name ?? '',
      last_name: person?.last_name ?? '',
      membership: person?.membership ? String(person.membership) : null,
    },
  })
  const [formError, setFormError] = useState<string>()

  const mutation = {
    meta: { errorHandledInline: true },
    onSuccess: () => {
      notifications.show({ color: 'green', message: t('staff.people.notifications.saved') })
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
  const create = useStaffMembersCreate({ mutation })
  const update = useStaffMembersPartialUpdate({ mutation })

  const submit = (values: FormValues) => {
    setFormError(undefined)
    const data = { ...values, membership: values.membership ? Number(values.membership) : null }
    if (person) update.mutate({ id: person.id, data })
    else create.mutate({ data })
  }
  const { errors } = form.formState

  return (
    <form noValidate onSubmit={form.handleSubmit(submit)}>
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        <TextInput
          label={t('staff.people.form.firstName')}
          required
          data-autofocus
          autoComplete="off"
          {...form.register('first_name')}
          error={errors.first_name?.message}
        />
        <TextInput
          label={t('staff.people.form.lastName')}
          autoComplete="off"
          {...form.register('last_name')}
          error={errors.last_name?.message}
        />
        <Controller
          control={form.control}
          name="membership"
          render={({ field }) => (
            <Select
              label={t('staff.people.form.account')}
              description={t('staff.people.form.accountHint')}
              placeholder={t('staff.people.form.accountPlaceholder')}
              data={accountOptions(accounts, people, person)}
              value={field.value}
              onChange={field.onChange}
              searchable
              clearable
              error={errors.membership?.message}
            />
          )}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={create.isPending || update.isPending}>
            {person ? t('common.save') : t('common.add')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
