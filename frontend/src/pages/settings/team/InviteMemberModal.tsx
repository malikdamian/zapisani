import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Button, Group, Modal, SimpleGrid, Stack, Text, TextInput } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMemo } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../../api/client'
import { InvitableRoleEnum } from '../../../api/generated/model'
import { useTeamMembershipsCreate } from '../../../api/generated/team/team'
import { useRefreshTeam } from './queries'
import { RoleSelect } from './RoleSelect'

// The length of first_name and last_name on Django's user model.
const NAME_MAX_LENGTH = 150

type Props = { opened: boolean; onClose: () => void }

export function InviteMemberModal({ opened, onClose }: Props) {
  const { t } = useTranslation()

  return (
    <Modal opened={opened} onClose={onClose} title={t('team.inviteForm.title')}>
      <InviteForm onDone={onClose} />
    </Modal>
  )
}

function InviteForm({ onDone }: { onDone: () => void }) {
  const { t } = useTranslation()
  const refreshTeam = useRefreshTeam()

  const schema = useMemo(() => {
    const name = z
      .string()
      .trim()
      .max(NAME_MAX_LENGTH, t('validation.maxLength', { max: NAME_MAX_LENGTH }))
    return z.object({
      email: z.email(t('validation.email')),
      first_name: name,
      last_name: name,
      role: z.enum(InvitableRoleEnum),
    })
  }, [t])
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: {
      email: '',
      first_name: '',
      last_name: '',
      role: InvitableRoleEnum.staff as InvitableRoleEnum,
    },
  })
  const { errors } = form.formState

  const invite = useTeamMembershipsCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (member) => {
        notifications.show({
          color: 'green',
          message: t('team.notifications.invited', { email: member.email }),
        })
        void refreshTeam()
        onDone()
      },
      onError: (error) => {
        const { email, role } = apiErrorMessages(error).fields
        if (email) form.setError('email', { message: email })
        if (role) form.setError('role', { message: role })
      },
    },
  })
  const error = invite.isError ? apiErrorMessages(invite.error) : undefined
  const formError =
    error && (error.message ?? (Object.keys(error.fields).length ? undefined : t('errors.generic')))

  return (
    <form noValidate onSubmit={form.handleSubmit((data) => invite.mutate({ data }))}>
      <Stack>
        <Text size="sm" c="dimmed">
          {t('team.inviteForm.description')}
        </Text>
        {formError && <Alert color="red">{formError}</Alert>}
        <TextInput
          label={t('common.email')}
          type="email"
          autoComplete="off"
          withAsterisk
          data-autofocus
          {...form.register('email')}
          error={errors.email?.message}
        />
        <SimpleGrid cols={{ base: 1, xs: 2 }}>
          <TextInput
            label={t('team.inviteForm.firstName')}
            autoComplete="off"
            {...form.register('first_name')}
            error={errors.first_name?.message}
          />
          <TextInput
            label={t('team.inviteForm.lastName')}
            autoComplete="off"
            {...form.register('last_name')}
            error={errors.last_name?.message}
          />
        </SimpleGrid>
        <Controller
          name="role"
          control={form.control}
          render={({ field }) => (
            <RoleSelect
              label={t('team.inviteForm.role')}
              withAsterisk
              value={field.value}
              onChange={field.onChange}
              current={[]}
              error={errors.role?.message}
            />
          )}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={invite.isPending}>
            {t('team.inviteForm.submit')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
