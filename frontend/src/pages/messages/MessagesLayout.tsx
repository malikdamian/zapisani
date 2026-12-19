import { useTranslation } from 'react-i18next'

import { useCurrentUser } from '../../auth/useMe'
import { visibleTabs } from '../../layout/moduleTabs'
import { ModuleTabsIndex, ModuleTabsLayout } from '../../layout/ModuleTabsLayout'
import { messagesTabs } from './tabs'

export function MessagesLayout() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const tabs = visibleTabs(messagesTabs, me.permissions).map((tab) => ({
    ...tab,
    label: t(`messaging.tabs.${tab.key}`),
  }))
  return <ModuleTabsLayout title={t('modules.messages')} tabs={tabs} />
}

export function MessagesIndex() {
  const me = useCurrentUser()
  return <ModuleTabsIndex tabs={visibleTabs(messagesTabs, me.permissions)} />
}
