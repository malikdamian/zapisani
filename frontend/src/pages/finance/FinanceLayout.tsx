import { useTranslation } from 'react-i18next'
import { useLocation, useSearchParams } from 'react-router'

import { useCurrentUser } from '../../auth/useMe'
import { activeTab, visibleTabs } from '../../layout/moduleTabs'
import { ModuleTabsIndex, ModuleTabsLayout } from '../../layout/ModuleTabsLayout'
import { FinancePeriodSwitcher } from './FinancePeriodSwitcher'
import { periodSearch } from './period'
import { financeTabs } from './tabs'

export function FinanceLayout() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const { pathname } = useLocation()
  const [params] = useSearchParams()
  const tabs = visibleTabs(financeTabs, me.permissions).map((tab) => ({
    ...tab,
    label: t(`finance.tabs.${tab.key}`),
  }))
  const active = activeTab(tabs, pathname)

  return (
    <ModuleTabsLayout
      title={t('modules.finance')}
      tabs={tabs}
      actions={active && <FinancePeriodSwitcher tab={active.key} />}
      // The period chosen on one tab stays when another one opens.
      tabSearch={(tab) => periodSearch(params, financeTabs[tab.key].period ?? 'any')}
    />
  )
}

export function FinanceIndex() {
  const me = useCurrentUser()
  return <ModuleTabsIndex tabs={visibleTabs(financeTabs, me.permissions)} />
}
