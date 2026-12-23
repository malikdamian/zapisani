import { useTranslation } from 'react-i18next'

import { useCurrentUser } from '../../auth/useMe'
import { visibleTabs } from '../../layout/moduleTabs'
import { ModuleTabsIndex, ModuleTabsLayout } from '../../layout/ModuleTabsLayout'
import { vouchersTabs } from './tabs'

export function VouchersLayout() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const tabs = visibleTabs(vouchersTabs, me.permissions).map((tab) => ({
    ...tab,
    label: t(`vouchers.tabs.${tab.key}`),
  }))

  return <ModuleTabsLayout title={t('modules.vouchers')} tabs={tabs} />
}

export function VouchersIndex() {
  const me = useCurrentUser()
  return <ModuleTabsIndex tabs={visibleTabs(vouchersTabs, me.permissions)} />
}
