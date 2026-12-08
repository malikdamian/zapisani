import { Avatar, Group, Menu, Stack, Text, UnstyledButton } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'

import { useAuthLogoutCreate } from '../api/generated/auth/auth'
import { useCurrentUser } from '../auth/useMe'
import { formatPersonName } from '../lib/format'

export function UserMenu() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  const logout = useAuthLogoutCreate({
    mutation: {
      onSuccess: () => {
        queryClient.clear()
        void navigate('/login', { replace: true })
      },
    },
  })
  const name = formatPersonName(me)

  return (
    <Menu position="bottom-end" width={240}>
      <Menu.Target>
        <UnstyledButton aria-label={t('shell.userMenu')}>
          <Group gap="xs" wrap="nowrap">
            <Avatar name={name} color="initials" size="md" />
            <Stack gap={0} visibleFrom="sm">
              <Text size="sm" fw={600}>
                {name}
              </Text>
              <Text size="xs" c="dimmed">
                {t(`roles.${me.role}`)} · {me.tenant.name}
              </Text>
            </Stack>
          </Group>
        </UnstyledButton>
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Label>{me.email}</Menu.Label>
        <Menu.Item color="red" onClick={() => logout.mutate()} disabled={logout.isPending}>
          {t('shell.logout')}
        </Menu.Item>
      </Menu.Dropdown>
    </Menu>
  )
}
