import { Avatar, Group, Menu, Stack, Text, UnstyledButton } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { IconUser } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'

import { useAuthLogoutCreate } from '../api/generated/auth/auth'
import { useCurrentUser } from '../auth/useMe'
import { formatPersonName } from '../lib/format'
import { ProfileModal } from './ProfileModal'

export function UserMenu() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [profileOpened, profile] = useDisclosure()

  const logout = useAuthLogoutCreate({
    mutation: {
      onSuccess: () => {
        queryClient.clear()
        void navigate('/login', { replace: true })
      },
    },
  })
  const name = formatPersonName(me)
  const hasName = Boolean(me.first_name || me.last_name)

  return (
    <>
      <Menu position="bottom-end" width={240}>
        <Menu.Target>
          <UnstyledButton data-touch aria-label={t('shell.userMenu')}>
            <Group gap="xs" wrap="nowrap">
              {/* Initials of an e-mail say little; a person without a name gets an icon. */}
              {hasName ? (
                <Avatar name={name} color="initials" size="md" />
              ) : (
                <Avatar size="md">
                  <IconUser size={16} />
                </Avatar>
              )}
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
          {me.staff_member != null && me.permissions.includes('view_own_earnings') && (
            <Menu.Item onClick={() => void navigate('/my-earnings')}>
              {t('payroll.mine.menu')}
            </Menu.Item>
          )}
          <Menu.Item onClick={profile.open}>{t('profile.menu')}</Menu.Item>
          <Menu.Item color="red" onClick={() => logout.mutate()} disabled={logout.isPending}>
            {t('shell.logout')}
          </Menu.Item>
        </Menu.Dropdown>
      </Menu>
      <ProfileModal opened={profileOpened} onClose={profile.close} />
    </>
  )
}
