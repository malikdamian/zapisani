import { Paper, SimpleGrid, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { DashboardSummary } from '../../../api/generated/model'
import { formatMoney, formatNumber, formatPercent } from '../../../lib/format'
import { changePercent } from './period'

type Tile = {
  key: 'revenue' | 'expenses' | 'profit' | 'margin'
  value: string
  negative?: boolean
  /** The change since a year earlier, and whether a rise is good news. */
  change: { text: string; value: number; goodWhenUp: boolean } | null
}

export function DashboardTiles({ summary }: { summary: DashboardSummary }) {
  const { t } = useTranslation()
  const { totals, previous } = summary
  const amountChange = (key: 'revenue' | 'expenses' | 'profit', goodWhenUp: boolean) => {
    const value = changePercent(totals[key], previous[key])
    if (value === null) return null
    const text = t('finance.dashboard.change', { change: formatNumber(value, { signed: true }) })
    return { text, value, goodWhenUp }
  }
  const marginChange = () => {
    if (totals.margin === null || previous.margin === null) return null
    const value = Number(totals.margin) - Number(previous.margin)
    const text = t('finance.dashboard.changePoints', {
      change: formatNumber(value, { signed: true }),
    })
    return { text, value, goodWhenUp: true }
  }
  const tiles: Tile[] = [
    { key: 'revenue', value: formatMoney(totals.revenue), change: amountChange('revenue', true) },
    {
      key: 'expenses',
      value: formatMoney(totals.expenses),
      change: amountChange('expenses', false),
    },
    {
      key: 'profit',
      value: formatMoney(totals.profit),
      negative: Number(totals.profit) < 0,
      change: amountChange('profit', true),
    },
    {
      key: 'margin',
      value: totals.margin === null ? '–' : formatPercent(totals.margin),
      negative: Number(totals.margin) < 0,
      change: marginChange(),
    },
  ]

  return (
    <SimpleGrid cols={{ base: 2, md: 4 }} spacing="sm">
      {tiles.map((tile) => (
        <Paper
          key={tile.key}
          withBorder
          p="md"
          radius="md"
          title={tile.key === 'margin' ? t('finance.dashboard.tiles.marginHint') : undefined}
        >
          <Text size="sm" c="dimmed">
            {t(`finance.dashboard.tiles.${tile.key}`)}
          </Text>
          <Text fw={700} fz="xl" c={tile.negative ? 'red.7' : undefined}>
            {tile.value}
          </Text>
          <Text size="xs" c={changeColor(tile.change)}>
            {tile.change ? tile.change.text : t('finance.dashboard.noComparison')}
          </Text>
        </Paper>
      ))}
    </SimpleGrid>
  )
}

function changeColor(change: Tile['change']): string {
  if (!change || Math.abs(change.value) < 0.05) return 'dimmed'
  return change.value > 0 === change.goodWhenUp ? 'teal.7' : 'red.7'
}
