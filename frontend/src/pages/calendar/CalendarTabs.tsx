import { Tabs } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'

import { useSalesToCloseList } from '../../api/generated/sales/sales'
import { useWaitlistList } from '../../api/generated/waitlist/waitlist'
import { useCurrentUser } from '../../auth/useMe'
import { canBook } from './visitForm'

const PATHS = {
  day: '/calendar',
  toClose: '/calendar/to-close',
  waitlist: '/calendar/waitlist',
} as const

/** "Dzień", "Do rozliczenia (N)" for people at the cash desk, and "Oczekujące (N)" for everyone
 * who books visits (WL-2). */
export function CalendarTabs({ active }: { active: keyof typeof PATHS }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const navigate = useNavigate()
  const closes = me.permissions.includes('cash_desk')
  const books = canBook(me)
  const open = useSalesToCloseList(undefined, { query: { enabled: closes } })
  const waiting = useWaitlistList(undefined, { query: { enabled: books } })
  if (!closes && !books) return null
  return (
    <Tabs
      style={{ flex: 'none', maxWidth: '100%' }}
      value={active}
      onChange={(value) => value && void navigate(PATHS[value as keyof typeof PATHS])}
    >
      <Tabs.List style={{ flexWrap: 'nowrap', overflowX: 'auto', overflowY: 'hidden' }}>
        <Tabs.Tab value="day">{t('calendar.tabs.day')}</Tabs.Tab>
        {closes && (
          <Tabs.Tab value="toClose">
            {t('calendar.tabs.toClose', { count: open.data?.length ?? 0 })}
          </Tabs.Tab>
        )}
        {books && (
          <Tabs.Tab value="waitlist">
            {t('calendar.tabs.waitlist', {
              count: waiting.data?.filter((entry) => !entry.is_expired).length ?? 0,
            })}
          </Tabs.Tab>
        )}
      </Tabs.List>
    </Tabs>
  )
}
