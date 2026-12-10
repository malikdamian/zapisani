import { AppShell, Burger, Group, NavLink, Text } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { useTranslation } from 'react-i18next'
import { Link, Outlet, useLocation } from 'react-router'

import { useCurrentUser } from '../auth/useMe'
import { visibleModules } from './modules'
import { UserMenu } from './UserMenu'

export function AppLayout() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const { pathname } = useLocation()
  const [menuOpened, menu] = useDisclosure()

  return (
    <AppShell
      header={{ height: 60 }}
      navbar={{ width: 230, breakpoint: 'sm', collapsed: { mobile: !menuOpened } }}
      padding="lg"
    >
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            <Burger
              opened={menuOpened}
              onClick={menu.toggle}
              hiddenFrom="sm"
              size="sm"
              aria-label={t('shell.toggleMenu')}
            />
            <Text fw={700} size="lg">
              {t('app.name')}
            </Text>
          </Group>
          <UserMenu />
        </Group>
      </AppShell.Header>

      <AppShell.Navbar p="sm">
        {visibleModules(me.permissions).map((module) => (
          <NavLink
            key={module.key}
            component={Link}
            to={module.path}
            label={t(`modules.${module.key}`)}
            active={pathname.startsWith(module.path)}
            onClick={menu.close}
          />
        ))}
      </AppShell.Navbar>

      {/* On a phone the page's main button covers the bottom corner; the page can scroll past it. */}
      <AppShell.Main bg="var(--app-background)" pb={{ base: 80, sm: 'lg' }}>
        <Outlet />
      </AppShell.Main>
    </AppShell>
  )
}
