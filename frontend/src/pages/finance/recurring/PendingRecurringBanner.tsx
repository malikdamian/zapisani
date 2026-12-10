import { Alert, Anchor, Group, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { useFinanceRecurringExpenseEntriesList } from '../../../api/generated/finance/finance'
import { formatMoney } from '../../../lib/format'
import { financeTabs } from '../tabs'
import { entriesTotal } from './schedule'

/** Shown on the expenses page, so entries to confirm are not missed. */
export function PendingRecurringBanner() {
  const { t } = useTranslation()
  const pending = useFinanceRecurringExpenseEntriesList({ status: 'pending' })
  const entries = pending.data ?? []
  if (entries.length === 0) return null

  return (
    <Alert color="orange" variant="light">
      <Group justify="space-between" gap="xs">
        <Text size="sm">
          {t('finance.recurring.pending.banner', {
            costs: t('finance.expenses.summary.count', { count: entries.length }),
            amount: formatMoney(entriesTotal(entries)),
          })}
        </Text>
        <Anchor component={Link} to={financeTabs.recurring.path} size="sm" fw={500}>
          {t('finance.recurring.pending.bannerLink')}
        </Anchor>
      </Group>
    </Alert>
  )
}
