import { Alert, Button, Checkbox, Group, Modal, SimpleGrid, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { Controller, useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import {
  type InvitableRoleEnum,
  type Membership,
  PermissionEnum,
} from '../../../api/generated/model'
import { useTeamMembershipsPartialUpdate } from '../../../api/generated/team/team'
import { useCurrentUser } from '../../../auth/useMe'
import { formatPersonName } from '../../../lib/format'
import { PERMISSION_GROUPS } from './permissions'
import { useRefreshTeam, useRoleDefaults } from './queries'
import { RoleSelect } from './RoleSelect'

const PERMISSION_ORDER = Object.values(PermissionEnum)

type Props = { opened: boolean; member: Membership | undefined; onClose: () => void }

export function EditMemberModal({ opened, member, onClose }: Props) {
  const { t } = useTranslation()

  return (
    <Modal opened={opened} onClose={onClose} title={t('team.editForm.title')} size="lg">
      {member && member.role !== 'owner' && (
        <EditForm member={member} role={member.role} onDone={onClose} />
      )}
    </Modal>
  )
}

type FormValues = { role: InvitableRoleEnum; permissions: PermissionEnum[] }

function EditForm({
  member,
  role,
  onDone,
}: {
  member: Membership
  role: InvitableRoleEnum
  onDone: () => void
}) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const roleDefaults = useRoleDefaults()
  const refreshTeam = useRefreshTeam()
  const form = useForm<FormValues>({
    defaultValues: { role, permissions: [...member.permissions] },
  })

  const update = useTeamMembershipsPartialUpdate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: () => {
        notifications.show({ color: 'green', message: t('team.notifications.updated') })
        void refreshTeam()
        onDone()
      },
    },
  })
  const error = update.isError ? apiErrorMessages(update.error) : undefined
  const notYours = PERMISSION_ORDER.some((permission) => !me.permissions.includes(permission))

  return (
    <form onSubmit={form.handleSubmit((data) => update.mutate({ id: member.id, data }))}>
      <Stack>
        <div>
          <Text fw={600}>{formatPersonName(member)}</Text>
          <Text size="sm" c="dimmed">
            {member.email}
          </Text>
        </div>
        {error && <Alert color="red">{error.message ?? t('errors.generic')}</Alert>}
        <Controller
          name="role"
          control={form.control}
          render={({ field }) => (
            <RoleSelect
              label={t('team.editForm.role')}
              description={t('team.editForm.roleChange')}
              value={field.value}
              onChange={(next) => {
                field.onChange(next)
                if (roleDefaults) {
                  form.setValue('permissions', roleDefaults[next], { shouldDirty: true })
                }
              }}
              current={member.permissions}
            />
          )}
        />
        <Controller
          name="permissions"
          control={form.control}
          render={({ field }) => (
            <Checkbox.Group
              label={t('team.editForm.permissions')}
              description={notYours ? t('team.editForm.notYours') : undefined}
              value={field.value}
              onChange={(values) =>
                field.onChange(PERMISSION_ORDER.filter((permission) => values.includes(permission)))
              }
            >
              <Stack gap="md" mt="xs">
                {PERMISSION_GROUPS.map((group) => (
                  <Stack key={group.key} gap="xs">
                    <Text size="sm" fw={600}>
                      {t(`permissions.groups.${group.key}`)}
                    </Text>
                    <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
                      {group.permissions.map((permission) => (
                        <Checkbox
                          key={permission}
                          value={permission}
                          label={t(`permissions.${permission}.label`)}
                          description={t(`permissions.${permission}.description`)}
                          disabled={!me.permissions.includes(permission)}
                        />
                      ))}
                    </SimpleGrid>
                  </Stack>
                ))}
              </Stack>
            </Checkbox.Group>
          )}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={update.isPending} disabled={!form.formState.isDirty}>
            {t('common.save')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
