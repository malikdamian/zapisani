import { Tabs } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'

import { useSalesToCloseList } from '../../api/generated/sales/sales'
import { useWaitlistList } from '../../api/generated/waitlist/waitlist'
import { closesVisits } from '../../auth/access'
import { useCurrentUser } from '../../auth/useMe'
import { useOnlineNews } from './online/useOnlineNews'
import { canBook } from './visitForm'

const PATHS = {
  day: '/calendar',
  toClose: '/calendar/to-close',
  waitlist: '/calendar/waitlist',
  online: '/calendar/online',
} as const

/** "Dzień", "Do rozliczenia (N)" for people who check out visits, and "Oczekujące (N)" for everyone
 * who books visits (WL-2). "Nowe z internetu (N)" is there only when it has something to show. */
export function CalendarTabs({ active }: { active: keyof typeof PATHS }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const navigate = useNavigate()
  const books = canBook(me)
  const closes = closesVisits(me)
  // Without an answer the tabs have no number, which says enough.
  const inline = { meta: { errorHandledInline: true } }
  const open = useSalesToCloseList(undefined, { query: { enabled: closes, ...inline } })
  const waiting = useWaitlistList(undefined, { query: { enabled: books, ...inline } })
  const news = useOnlineNews().data?.length ?? 0
  const online = news > 0 || active === 'online'
  if (!closes && !books && !online) return null
  return (
    <Tabs
      style={{ flex: 'none', maxWidth: '100%' }}
      value={active}
      onChange={(value) => value && void navigate(PATHS[value as keyof typeof PATHS])}
    >
      <Tabs.List style={{ flexWrap: 'nowrap', overflowX: 'auto', overflowY: 'hidden' }}>
        <Tabs.Tab value="day">{t('calendar.tabs.day')}</Tabs.Tab>
        {/* Second, or a phone would hide it past the edge. */}
        {online && (
          <Tabs.Tab value="online" fw={news > 0 ? 600 : undefined}>
            {t('calendar.tabs.online', { count: news })}
          </Tabs.Tab>
        )}
        {closes && (
          <Tabs.Tab value="toClose">
            {open.data
              ? t('calendar.tabs.toClose', { count: open.data.length })
              : t('calendar.tabs.toCloseUncounted')}
          </Tabs.Tab>
        )}
        {books && (
          <Tabs.Tab value="waitlist">
            {waiting.data
              ? t('calendar.tabs.waitlist', {
                  count: waiting.data.filter((entry) => !entry.is_expired).length,
                })
              : t('calendar.tabs.waitlistUncounted')}
          </Tabs.Tab>
        )}
      </Tabs.List>
    </Tabs>
  )
}
