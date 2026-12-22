import { ActionIcon, AppShell, Burger, Group, Text, UnstyledButton } from '@mantine/core'
import { useDisclosure, useMediaQuery } from '@mantine/hooks'
import { IconLayoutSidebarLeftCollapse, IconLayoutSidebarLeftExpand } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, Navigate, Outlet } from 'react-router'

import { useCurrentUser } from '../auth/useMe'
import { startPath } from './modules'
import { QuickSearch } from './QuickSearch'
import { SideMenu } from './SideMenu'
import { UserMenu } from './UserMenu'

/** "/" opens the first module the person can use. */
export function StartPage() {
  const me = useCurrentUser()
  return <Navigate to={startPath(me.permissions)} replace />
}

export function AppLayout() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const [menuOpened, menu] = useDisclosure()
  const queryClient = useQueryClient()
  // Folded to icons on a laptop to give the calendar more width (FIX-5, UX-2); remembered per
  // person. A phone opens the whole menu.
  const menuKey = `zapisani.menuHidden.${me.id}`
  const [menuHidden, setMenuHidden] = useState(() => localStorage.getItem(menuKey) === '1')
  const toggleMenu = () => {
    localStorage.setItem(menuKey, menuHidden ? '0' : '1')
    setMenuHidden(!menuHidden)
  }
  const isPhone = useMediaQuery('(max-width: 48em)') ?? false
  const rail = menuHidden && !isPhone

  return (
    <AppShell
      header={{ height: 60 }}
      navbar={{
        width: menuHidden ? 60 : 230,
        breakpoint: 'sm',
        collapsed: { mobile: !menuOpened },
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

      <AppShell.Navbar p={rail ? 'xs' : 'sm'}>
        <SideMenu rail={rail} onOpen={menu.close} />
      </AppShell.Navbar>

      {/* On a phone the page's main button covers the bottom corner; the page can scroll past it. */}
      <AppShell.Main bg="var(--app-background)" pb={{ base: 80, sm: 'lg' }}>
        <Outlet />
      </AppShell.Main>
    </AppShell>
  )
}
