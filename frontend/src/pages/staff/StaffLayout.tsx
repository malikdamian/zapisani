import { useTranslation } from 'react-i18next'

import { useCurrentUser } from '../../auth/useMe'
import { hasAnyPermission, TEAM } from '../../layout/modules'
import { visibleTabs } from '../../layout/moduleTabs'
import { ModuleTabsIndex, ModuleTabsLayout } from '../../layout/ModuleTabsLayout'
import { staffTabs } from './tabs'

export function StaffLayout() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const tabs = visibleTabs(staffTabs, me.permissions).map((tab) => ({
    ...tab,
    label: t(`staff.tabs.${tab.key}`),
  }))

  return (
    <ModuleTabsLayout
      title={t(hasAnyPermission(me.permissions, TEAM) ? 'modules.staff' : 'modules.mySchedule')}
      tabs={tabs}
    />
  )
}

export function StaffIndex() {
  const me = useCurrentUser()
  return <ModuleTabsIndex tabs={visibleTabs(staffTabs, me.permissions)} />
}
