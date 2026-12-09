import { Alert, Anchor, Group, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { useFinanceRecurringExpenseEntriesList } from '../../../api/generated/finance/finance'
import { financeTabs } from '../tabs'

/** Shown on the expenses page, so entries to confirm are not missed. */
export function PendingRecurringBanner() {
  const { t } = useTranslation()
  const pending = useFinanceRecurringExpenseEntriesList({ status: 'pending' })
  const count = pending.data?.length ?? 0
  if (count === 0) return null

  return (
    <Alert color="blue" variant="light">
      <Group justify="space-between" gap="xs">
        <Text size="sm">{t('finance.recurring.pending.banner', { count })}</Text>
        <Anchor component={Link} to={financeTabs.recurring.path} size="sm" fw={500}>
          {t('finance.recurring.pending.bannerLink')}
        </Anchor>
      </Group>
    </Alert>
  )
}
