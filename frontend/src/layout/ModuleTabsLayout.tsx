import { Group, NativeSelect, Stack, Tabs, Title } from '@mantine/core'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Navigate, Outlet, useLocation, useNavigate } from 'react-router'

import { ComingSoonNotice } from '../pages/ComingSoonPage'
import { activeTab } from './moduleTabs'

type Tab<K extends string> = { key: K; path: string; label: string }

type Props<K extends string> = {
  title: string
  tabs: Tab<K>[]
  /** Shown next to the title on every tab, e.g. the module's period. */
  actions?: ReactNode
  /** Added to a tab's address when it opens, e.g. "?month=2026-11". */
  tabSearch?: (tab: Tab<K>) => string
}

/** A module page with tabs; each tab is a child route. */
export function ModuleTabsLayout<K extends string>({ title, tabs, actions, tabSearch }: Props<K>) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const active = activeTab(tabs, pathname)
  const open = (key: string | null) => {
    const tab = tabs.find((candidate) => candidate.key === key)
    if (tab) void navigate(tab.path + (tabSearch?.(tab) ?? ''))
  }

  return (
    <Stack>
      <Group justify="space-between" gap="sm">
        <Title order={1} size="h2">
          {title}
        </Title>
        {actions}
      </Group>
      {tabs.length > 0 && (
        <>
          {/* A phone has no room for the tabs in one row. */}
          <NativeSelect
            hiddenFrom="sm"
            aria-label={t('shell.tab')}
            value={active?.key ?? ''}
            onChange={(event) => open(event.currentTarget.value)}
            data={tabs.map((tab) => ({ value: tab.key, label: tab.label }))}
          />
          <Tabs visibleFrom="sm" value={active?.key ?? null} onChange={open}>
            <Tabs.List style={{ flexWrap: 'nowrap', overflowX: 'auto', overflowY: 'hidden' }}>
              {tabs.map((tab) => (
                <Tabs.Tab key={tab.key} value={tab.key}>
                  {tab.label}
                </Tabs.Tab>
              ))}
            </Tabs.List>
          </Tabs>
        </>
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
