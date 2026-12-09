import { Paper, SimpleGrid, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { RevenueSource, RevenueSummary } from '../../../api/generated/model'
import { formatMoney } from '../../../lib/format'
import { sourceTotals } from './revenue'

type Props = { sources: readonly RevenueSource[]; summary: RevenueSummary | undefined }

/** The month's total, then each source in its order. */
export function RevenueTotals({ sources, summary }: Props) {
  const { t } = useTranslation()

  return (
    <SimpleGrid cols={{ base: 2, md: 4 }} spacing="sm">
      <Paper withBorder p="sm" radius="md" bg="var(--mantine-color-default-hover)">
        <Text size="sm" c="dimmed">
          {t('finance.revenue.monthTotal')}
        </Text>
        <Text fw={700} size="lg">
          {formatMoney(summary?.gross_total ?? 0)}
        </Text>
      </Paper>
      {sourceTotals(sources, summary).map(({ source, totals }) => (
        <Paper key={source.id} withBorder p="sm" radius="md">
          <Text size="sm" c="dimmed" lineClamp={2}>
            {source.name}
          </Text>
          <Text fw={600} size="lg">
            {formatMoney(totals?.gross_total ?? 0)}
          </Text>
          {source.tracks_purchase_cost && totals && Number(totals.purchase_cost_total) > 0 && (
            <Text size="xs" c="dimmed">
              {t('finance.revenue.margin', { amount: formatMoney(totals.margin_total) })}
            </Text>
          )}
        </Paper>
      ))}
    </SimpleGrid>
  )
}
