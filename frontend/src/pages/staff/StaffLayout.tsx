import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'

import { useCurrentUser } from '../../auth/useMe'
import { hasAnyPermission, TEAM } from '../../layout/modules'
import { visibleTabs } from '../../layout/moduleTabs'
import { ModuleTabsIndex, ModuleTabsLayout } from '../../layout/ModuleTabsLayout'
import { chosenPerson, personSearch } from './schedule/schedule'
import { staffTabs } from './tabs'

export function StaffLayout() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const [params] = useSearchParams()
  const tabs = visibleTabs(staffTabs, me.permissions).map((tab) => ({
    ...tab,
    label: t(`staff.tabs.${tab.key}`),
  }))

  return (
    <ModuleTabsLayout
      title={t(hasAnyPermission(me.permissions, TEAM) ? 'modules.staff' : 'modules.mySchedule')}
      tabs={tabs}
      // The person chosen in Grafik is filled in when time off is added in Urlopy.
      tabSearch={(tab) => (tab.key === 'people' ? '' : personSearch(chosenPerson(params)))}
    />
  )
}

export function StaffIndex() {
  const me = useCurrentUser()
  return <ModuleTabsIndex tabs={visibleTabs(staffTabs, me.permissions)} />
}
