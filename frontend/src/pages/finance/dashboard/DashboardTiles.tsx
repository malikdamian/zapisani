import { Paper, SimpleGrid, Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { DashboardSummary } from '../../../api/generated/model'
import { formatDayOfMonth, formatMoney, formatNumber, formatPercent } from '../../../lib/format'
import { changePercent, comparisonLabel, hasComparison, isMonthInProgress } from './period'

type Tile = {
  key: 'revenue' | 'expenses' | 'profit' | 'margin'
  value: string
  negative?: boolean
  /** The line under the value: the change since the comparison period, or a note. */
  note: { text: string; color: string } | null
}

export function DashboardTiles({ summary }: { summary: DashboardSummary }) {
  const { t } = useTranslation()
  const { totals, previous } = summary
  const compared = hasComparison(previous)
  // Early in a month its whole-month costs (pay, rent) are in, but most revenue is not.
  const inProgress = isMonthInProgress(summary)

  const change = (value: number | null, text: string, goodWhenUp: boolean) =>
    compared && value !== null ? { text, color: changeColor(value, goodWhenUp) } : null
  const amountNote = (key: 'revenue' | 'expenses' | 'profit', goodWhenUp: boolean) => {
    const value = changePercent(totals[key], previous[key])
    const text = t('finance.dashboard.change', {
      change: formatNumber(value ?? 0, { signed: true }),
    })
    return change(value, text, goodWhenUp)
  }
  const marginNote = () => {
    if (inProgress) return { text: t('finance.dashboard.tiles.marginLater'), color: 'dimmed' }
    if (totals.margin === null || previous.margin === null) return null
    const value = Number(totals.margin) - Number(previous.margin)
    const text = t('finance.dashboard.changePoints', {
      change: formatNumber(value, { signed: true }),
    })
    return change(value, text, true)
  }

  const tiles: Tile[] = [
    { key: 'revenue', value: formatMoney(totals.revenue), note: amountNote('revenue', true) },
    { key: 'expenses', value: formatMoney(totals.expenses), note: amountNote('expenses', false) },
    {
      key: 'profit',
      value: formatMoney(totals.profit),
      negative: !inProgress && Number(totals.profit) < 0,
      note: amountNote('profit', true),
    },
    {
      key: 'margin',
      value: inProgress || totals.margin === null ? '–' : formatPercent(totals.margin),
      negative: !inProgress && Number(totals.margin) < 0,
      note: marginNote(),
    },
  ]

  const period = comparisonLabel(summary.comparison)
  const comparison = compared
    ? t('finance.dashboard.comparison.with', { period })
    : t('finance.dashboard.comparison.none', { period })

  return (
    <Stack gap="xs">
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
            {/* A non-breaking space keeps the tiles the same height without a note. */}
            <Text size="xs" c={tile.note?.color ?? 'dimmed'}>
              {tile.note?.text ?? ' '}
            </Text>
          </Paper>
        ))}
      </SimpleGrid>
      <Text size="xs" c="dimmed">
        {summary.until
          ? t('finance.dashboard.comparison.until', {
              day: formatDayOfMonth(summary.until),
              comparison,
            })
          : comparison}
        {inProgress && ` ${t('finance.dashboard.comparison.inProgress')}`}
      </Text>
    </Stack>
  )
}

function changeColor(value: number, goodWhenUp: boolean): string {
  if (Math.abs(value) < 0.05) return 'dimmed'
  return value > 0 === goodWhenUp ? 'teal.7' : 'red.7'
}
