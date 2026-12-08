import { Stack, Tabs, Title } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Navigate, Outlet, useLocation, useNavigate } from 'react-router'

import { useCurrentUser } from '../../auth/useMe'
import { ComingSoonNotice } from '../ComingSoonPage'
import { visibleSettingsTabs } from './tabs'

export function SettingsLayout() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const tabs = visibleSettingsTabs(me.permissions)
  const active = tabs.find((tab) => pathname.startsWith(tab.path))

  return (
    <Stack>
      <Title order={1} size="h2">
        {t('modules.settings')}
      </Title>
      {tabs.length > 0 && (
        <Tabs
          value={active?.key ?? null}
          onChange={(key) => {
            const tab = tabs.find((candidate) => candidate.key === key)
            if (tab) void navigate(tab.path)
          }}
        >
          <Tabs.List>
            {tabs.map((tab) => (
              <Tabs.Tab key={tab.key} value={tab.key}>
                {t(`settings.tabs.${tab.key}`)}
              </Tabs.Tab>
            ))}
          </Tabs.List>
        </Tabs>
      )}
      <Outlet />
    </Stack>
  )
}

/** `/settings` opens the first tab the person may use. */
export function SettingsIndex() {
  const me = useCurrentUser()
  const [first] = visibleSettingsTabs(me.permissions)
  return first ? <Navigate to={first.path} replace /> : <ComingSoonNotice />
}
