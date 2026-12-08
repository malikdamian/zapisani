import { useTranslation } from 'react-i18next'

import { useCurrentUser } from '../../auth/useMe'
import { visibleTabs } from '../../layout/moduleTabs'
import { ModuleTabsIndex, ModuleTabsLayout } from '../../layout/ModuleTabsLayout'
import { financeTabs } from './tabs'

export function FinanceLayout() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const tabs = visibleTabs(financeTabs, me.permissions).map((tab) => ({
    ...tab,
    label: t(`finance.tabs.${tab.key}`),
  }))

  return <ModuleTabsLayout title={t('modules.finance')} tabs={tabs} />
}

export function FinanceIndex() {
  const me = useCurrentUser()
  return <ModuleTabsIndex tabs={visibleTabs(financeTabs, me.permissions)} />
}
