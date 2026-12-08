import { useTranslation } from 'react-i18next'

import { useCurrentUser } from '../../auth/useMe'
import { visibleTabs } from '../../layout/moduleTabs'
import { ModuleTabsIndex, ModuleTabsLayout } from '../../layout/ModuleTabsLayout'
import { settingsTabs } from './tabs'

export function SettingsLayout() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const tabs = visibleTabs(settingsTabs, me.permissions).map((tab) => ({
    ...tab,
    label: t(`settings.tabs.${tab.key}`),
  }))

  return <ModuleTabsLayout title={t('modules.settings')} tabs={tabs} />
}

export function SettingsIndex() {
  const me = useCurrentUser()
  return <ModuleTabsIndex tabs={visibleTabs(settingsTabs, me.permissions)} />
}
