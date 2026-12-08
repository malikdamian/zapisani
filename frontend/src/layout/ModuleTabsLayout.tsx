import { Stack, Tabs, Title } from '@mantine/core'
import { Navigate, Outlet, useLocation, useNavigate } from 'react-router'

import { ComingSoonNotice } from '../pages/ComingSoonPage'

type Tab = { key: string; path: string; label: string }

/** A module page with tabs; each tab is a child route. */
export function ModuleTabsLayout({ title, tabs }: { title: string; tabs: Tab[] }) {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const active = tabs.find((tab) => pathname.startsWith(tab.path))

  return (
    <Stack>
      <Title order={1} size="h2">
        {title}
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
                {tab.label}
              </Tabs.Tab>
            ))}
          </Tabs.List>
        </Tabs>
      )}
      <Outlet />
    </Stack>
  )
}

/** The module's address opens the first tab the person may use. */
export function ModuleTabsIndex({ tabs }: { tabs: { path: string }[] }) {
  const [first] = tabs
  return first ? <Navigate to={first.path} replace /> : <ComingSoonNotice />
}
