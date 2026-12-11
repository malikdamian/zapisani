import { useTranslation } from 'react-i18next'

import { useCurrentUser } from '../../auth/useMe'
import { visibleTabs } from '../../layout/moduleTabs'
import { ModuleTabsIndex, ModuleTabsLayout } from '../../layout/ModuleTabsLayout'
import { servicesTabs } from './tabs'

export function ServicesLayout() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const tabs = visibleTabs(servicesTabs, me.permissions).map((tab) => ({
    ...tab,
    label: t(`services.tabs.${tab.key}`),
  }))

  return <ModuleTabsLayout title={t('modules.services')} tabs={tabs} />
}

export function ServicesIndex() {
  const me = useCurrentUser()
  return <ModuleTabsIndex tabs={visibleTabs(servicesTabs, me.permissions)} />
}
