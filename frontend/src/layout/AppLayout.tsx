import {
  ActionIcon,
  AppShell,
  Badge,
  Burger,
  Divider,
  Group,
  NavLink,
  Text,
  UnstyledButton,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { IconLayoutSidebarLeftCollapse, IconLayoutSidebarLeftExpand } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, Navigate, Outlet, useLocation } from 'react-router'

import { useCurrentUser } from '../auth/useMe'
import { menuModules, startPath } from './modules'
import { QuickSearch } from './QuickSearch'
import { UserMenu } from './UserMenu'

/** "/" opens the first module the person can use. */
export function StartPage() {
  const me = useCurrentUser()
  return <Navigate to={startPath(me.permissions)} replace />
}

export function AppLayout() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const { pathname } = useLocation()
  const [menuOpened, menu] = useDisclosure()
  const menuItems = menuModules(me.permissions)
  const queryClient = useQueryClient()
  // Hidden on a laptop to give the calendar the full width (FIX-5); remembered per person.
  const menuKey = `zapisani.menuHidden.${me.id}`
  const [menuHidden, setMenuHidden] = useState(() => localStorage.getItem(menuKey) === '1')
  const toggleMenu = () => {
    localStorage.setItem(menuKey, menuHidden ? '0' : '1')
    setMenuHidden(!menuHidden)
  }

  return (
    <AppShell
      header={{ height: 60 }}
      navbar={{
        width: 230,
        breakpoint: 'sm',
        collapsed: { mobile: !menuOpened, desktop: menuHidden },
      }}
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
            <ActionIcon
              variant="subtle"
              color="gray"
              visibleFrom="sm"
              aria-label={t(menuHidden ? 'shell.showMenu' : 'shell.hideMenu')}
              aria-pressed={!menuHidden}
              onClick={toggleMenu}
            >
              {menuHidden ? (
                <IconLayoutSidebarLeftExpand size={16} />
              ) : (
                <IconLayoutSidebarLeftCollapse size={16} />
              )}
            </ActionIcon>
            <UnstyledButton
              component={Link}
              to={startPath(me.permissions)}
              aria-label={t('shell.home')}
              onClick={() => {
                menu.close()
                void queryClient.invalidateQueries()
              }}
            >
              <Text fw={700} size="lg">
                {t('app.name')}
              </Text>
            </UnstyledButton>
          </Group>
          <Group gap="sm" wrap="nowrap">
            <QuickSearch />
            <UserMenu />
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar p="sm">
        {menuItems.ready.map((module) => (
          <NavLink
            key={module.key}
            component={Link}
            to={module.path}
            label={t(`modules.${module.key}`)}
            active={pathname.startsWith(module.path)}
            onClick={menu.close}
          />
        ))}
        {menuItems.soon.length > 0 && <Divider my="sm" />}
        {menuItems.soon.map((module) => (
          <NavLink
            key={module.key}
            label={t(`modules.${module.key}`)}
            disabled
            rightSection={
              <Badge size="xs" variant="light" color="gray">
                {t('shell.soon')}
              </Badge>
            }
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
