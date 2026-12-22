import { Box, Group, NativeSelect, NavLink, Stack, Title } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Link, Outlet, useLocation, useNavigate } from 'react-router'

import { useCurrentUser } from '../../auth/useMe'
import { activeTab, visibleTabs } from '../../layout/moduleTabs'
import { ModuleTabsIndex } from '../../layout/ModuleTabsLayout'
import { settingsTabs } from './tabs'

/** Ustawienia (UX-6): a list of sections on the left, a select on a phone. */
export function SettingsLayout() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const sections = visibleTabs(settingsTabs, me.permissions).map((section) => ({
    ...section,
    label: t(`settings.tabs.${section.key}`),
  }))
  const active = activeTab(sections, pathname)

  return (
    <Stack>
      <Title order={1} size="h2">
        {t('modules.settings')}
      </Title>
      {sections.length > 1 && (
        <NativeSelect
          hiddenFrom="sm"
          aria-label={t('settings.section')}
          value={active?.path ?? ''}
          onChange={(event) => void navigate(event.currentTarget.value)}
          data={sections.map((section) => ({ value: section.path, label: section.label }))}
        />
      )}
      <Group align="flex-start" gap="lg" wrap="nowrap">
        {sections.length > 1 && (
          <Box
            component="nav"
            aria-label={t('settings.section')}
            visibleFrom="sm"
            w={220}
            style={{ flex: 'none' }}
          >
            {sections.map((section) => (
              <NavLink
                key={section.key}
                component={Link}
                to={section.path}
                label={section.label}
                active={section.key === active?.key}
                aria-current={section.key === active?.key ? 'page' : undefined}
              />
            ))}
          </Box>
        )}
        <Box style={{ flex: 1, minWidth: 0 }}>
          <Outlet />
        </Box>
      </Group>
    </Stack>
  )
}

export function SettingsIndex() {
  const me = useCurrentUser()
  return <ModuleTabsIndex tabs={visibleTabs(settingsTabs, me.permissions)} />
}
