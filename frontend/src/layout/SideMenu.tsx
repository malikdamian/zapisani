import { AppShell, Badge, Divider, NavLink, Stack, Text, Tooltip } from '@mantine/core'
import {
  type Icon,
  IconCalendar,
  IconCalendarUser,
  IconCash,
  IconChartPie,
  IconGift,
  IconMessage,
  IconReportAnalytics,
  IconScissors,
  IconSettings,
  IconUser,
  IconUsersGroup,
  IconWallet,
} from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation } from 'react-router'

import { useCurrentUser } from '../auth/useMe'
import { activeMenuItem, type MenuGroup, menuGroups, type MenuItem } from './modules'

const ICONS: Record<MenuItem['key'], Icon> = {
  calendar: IconCalendar,
  clients: IconUser,
  cashDesk: IconCash,
  vouchers: IconGift,
  services: IconScissors,
  staff: IconUsersGroup,
  mySchedule: IconCalendarUser,
  messages: IconMessage,
  finance: IconChartPie,
  payroll: IconWallet,
  reports: IconReportAnalytics,
  settings: IconSettings,
}

type Props = {
  /** Only the icons, with the names as tooltips. */
  rail: boolean
  onOpen: () => void
}

/** The side menu (UX-2): daily things first, then the salon and the money; settings at the end. */
export function SideMenu({ rail, onOpen }: Props) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const { pathname } = useLocation()
  const groups = menuGroups(me.permissions)
  const active = activeMenuItem(groups, pathname)

  const section = (group: MenuGroup) => (
    <div key={group.key} role="group" aria-label={t(`shell.groups.${group.key}`)}>
      {!rail && group.key !== 'settings' && (
        <Text size="xs" fw={600} c="dimmed" px="sm" pb={4}>
          {t(`shell.groups.${group.key}`)}
        </Text>
      )}
      {group.items.map((item) => {
        const ItemIcon = ICONS[item.key]
        const name = t(`modules.${item.key}`)
        const look = {
          label: rail ? undefined : name,
          'aria-label': rail ? name : undefined,
          leftSection: <ItemIcon size={16} />,
          py: 7,
          styles: rail ? { root: { justifyContent: 'center' }, section: { margin: 0 } } : undefined,
        }
        return (
          <Tooltip key={item.key} label={name} position="right" disabled={!rail}>
            {item.ready ? (
              <NavLink
                {...look}
                component={Link}
                to={item.path}
                active={item.key === active}
                aria-current={item.key === active ? 'page' : undefined}
                onClick={onOpen}
              />
            ) : (
              <NavLink
                {...look}
                disabled
                rightSection={
                  rail ? undefined : (
                    <Badge size="xs" variant="light" color="gray">
                      {t('shell.soon')}
                    </Badge>
                  )
                }
              />
            )}
          </Tooltip>
        )
      })}
    </div>
  )

  return (
    <>
      <AppShell.Section grow style={{ overflowY: 'auto' }}>
        <Stack gap={rail ? 'xs' : 'md'}>
          {groups.filter((group) => group.key !== 'settings').map(section)}
        </Stack>
      </AppShell.Section>
      {groups
        .filter((group) => group.key === 'settings')
        .map((group) => (
          <AppShell.Section key={group.key}>
            <Divider my="xs" />
            {section(group)}
          </AppShell.Section>
        ))}
    </>
  )
}
