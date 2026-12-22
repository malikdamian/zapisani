import { Tabs } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'

import { useSalesToCloseList } from '../../api/generated/sales/sales'
import { useCurrentUser } from '../../auth/useMe'

/** "Dzień" and "Do rozliczenia (N)" (mockup "Do rozliczenia"), for people at the cash desk. */
export function CalendarTabs({ active }: { active: 'day' | 'toClose' }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const navigate = useNavigate()
  const shown = me.permissions.includes('cash_desk')
  const open = useSalesToCloseList(undefined, { query: { enabled: shown } })
  if (!shown) return null
  return (
    <Tabs
      style={{ flex: 'none' }}
      value={active}
      onChange={(value) => void navigate(value === 'toClose' ? '/calendar/to-close' : '/calendar')}
    >
      <Tabs.List style={{ flexWrap: 'nowrap' }}>
        <Tabs.Tab value="day">{t('calendar.tabs.day')}</Tabs.Tab>
        <Tabs.Tab value="toClose">
          {t('calendar.tabs.toClose', { count: open.data?.length ?? 0 })}
        </Tabs.Tab>
      </Tabs.List>
    </Tabs>
  )
}
