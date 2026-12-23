import { ActionIcon, AppShell, Burger, Group, Text, UnstyledButton } from '@mantine/core'
import { useDisclosure, useMediaQuery } from '@mantine/hooks'
import { IconLayoutSidebarLeftCollapse, IconLayoutSidebarLeftExpand } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, Navigate, Outlet } from 'react-router'

import { findsClients } from '../auth/access'
import { useCurrentUser } from '../auth/useMe'
import { needsMenu, startPath } from './modules'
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
  // Folded to icons to give the calendar more width (FIX-5, UX-2); remembered per person, apart
  // for a tablet in portrait, where it starts folded (UXR-2). A phone opens the whole menu.
  const narrow = useMediaQuery('(max-width: 64em)', false, { getInitialValueInEffect: false })
  const keys = {
    wide: `zapisani.menuHidden.${me.id}`,
    narrow: `zapisani.menuHidden.narrow.${me.id}`,
  }
  const [folded, setFolded] = useState(() => ({
    wide: localStorage.getItem(keys.wide) === '1',
    narrow: localStorage.getItem(keys.narrow) !== '0',
  }))
  const size = narrow ? 'narrow' : 'wide'
  const menuHidden = folded[size]
  const toggleMenu = () => {
    localStorage.setItem(keys[size], menuHidden ? '0' : '1')
    setFolded({ ...folded, [size]: !menuHidden })
  }
  // 768 px, a tablet in portrait, is already wide enough for the menu (Mantine's `sm`).
  const isPhone = useMediaQuery('(max-width: 47.99em)') ?? false
  const rail = menuHidden && !isPhone
  const hasMenu = needsMenu(me.permissions)

  return (
    <AppShell
      header={{ height: 60 }}
      navbar={
        hasMenu
          ? {
              width: menuHidden ? 60 : 230,
              breakpoint: 'sm',
              collapsed: { mobile: !menuOpened },
            }
          : undefined
      }
      padding="lg"
    >
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            {hasMenu && (
              <>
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
              </>
            )}
            <UnstyledButton
              data-touch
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
            {findsClients(me) && <QuickSearch />}
            <UserMenu />
          </Group>
        </Group>
      </AppShell.Header>

      {hasMenu && (
        <AppShell.Navbar p={rail ? 'xs' : 'sm'}>
          <SideMenu rail={rail} onOpen={menu.close} />
        </AppShell.Navbar>
      )}

      {/* On a phone the page's main button covers the bottom corner; the page can scroll past it. */}
      <AppShell.Main bg="var(--app-background)" pb={{ base: 80, sm: 'lg' }}>
        <Outlet />
      </AppShell.Main>
    </AppShell>
  )
}
