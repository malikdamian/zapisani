import { Tabs } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'

import { useReturnsList } from '../../api/generated/returns/returns'
import { useCurrentUser } from '../../auth/useMe'

const PATHS = { list: '/clients', due: '/clients/due' } as const

/** "Lista klientek" and "Czas na wizytę (N)" (RET-4); one list alone needs no tabs. */
export function ClientsTabs({ active }: { active: keyof typeof PATHS }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const navigate = useNavigate()
  const seesDue = me.permissions.includes('manage_all_bookings')
  // Without an answer the tab has no number, which says enough.
  const due = useReturnsList(undefined, {
    query: { enabled: seesDue, meta: { errorHandledInline: true } },
  })
  if (!seesDue) return null
  return (
    <Tabs
      value={active}
      onChange={(value) => value && void navigate(PATHS[value as keyof typeof PATHS])}
    >
      <Tabs.List style={{ flexWrap: 'nowrap', overflowX: 'auto', overflowY: 'hidden' }}>
        <Tabs.Tab value="list">{t('clients.tabs.list')}</Tabs.Tab>
        <Tabs.Tab value="due">
          {due.data
            ? t('clients.tabs.due', { count: due.data.counts.all })
            : t('clients.tabs.dueUncounted')}
        </Tabs.Tab>
      </Tabs.List>
    </Tabs>
  )
}
