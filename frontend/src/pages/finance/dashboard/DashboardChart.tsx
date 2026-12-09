import { CompositeChart, type CompositeChartSeries } from '@mantine/charts'
import dayjs from 'dayjs'
import { useTranslation } from 'react-i18next'

import type { DashboardMonth } from '../../../api/generated/model'
import { formatMoney } from '../../../lib/format'

// "18 tys." on the axis; the tooltip shows exact amounts.
const compact = new Intl.NumberFormat('pl-PL', { notation: 'compact', maximumFractionDigits: 1 })

type Props = {
  months: readonly DashboardMonth[]
  compare: boolean
  /** A month to mark with a line ("YYYY-MM"). */
  highlight?: string
}

/** Revenue and costs as bars and what is left as a line, month by month. */
export function DashboardChart({ months, compare, highlight }: Props) {
  const { t } = useTranslation()
  const years = new Set(months.map((row) => row.month.slice(0, 4)))
  const label = (month: string) => dayjs(`${month}-01`).format(years.size > 1 ? 'MMM YY' : 'MMM')
  const data = months.map((row) => ({
    label: label(row.month),
    revenue: Number(row.revenue),
    expenses: Number(row.expenses),
    profit: Number(row.profit),
    previous_revenue: Number(row.previous_revenue),
    previous_expenses: Number(row.previous_expenses),
  }))
  const series: CompositeChartSeries[] = [
    { name: 'revenue', label: t('finance.dashboard.chart.revenue'), color: 'teal.6', type: 'bar' },
    ...(compare
      ? [
          {
            name: 'previous_revenue',
            label: t('finance.dashboard.chart.previousRevenue'),
            color: 'teal.2',
            type: 'bar' as const,
          },
        ]
      : []),
    { name: 'expenses', label: t('finance.dashboard.chart.expenses'), color: 'red.5', type: 'bar' },
    ...(compare
      ? [
          {
            name: 'previous_expenses',
            label: t('finance.dashboard.chart.previousExpenses'),
            color: 'red.2',
            type: 'bar' as const,
          },
        ]
      : []),
    { name: 'profit', label: t('finance.dashboard.chart.profit'), color: 'blue.7', type: 'line' },
  ]
  const order = series.map((item) => item.name)

  return (
    <CompositeChart
      // Recharts adds bars switched on later at the end; drawing again keeps the series order.
      key={String(compare)}
      h={320}
      data={data}
      dataKey="label"
      series={series}
      curveType="linear"
      maxBarWidth={28}
      valueFormatter={formatMoney}
      yAxisProps={{ tickFormatter: (value: number) => compact.format(value), width: 64 }}
      withLegend
      // Recharts sorts the legend by name; keep the order of the bars.
      legendProps={{
        verticalAlign: 'bottom',
        itemSorter: (item) => order.indexOf(String(item.dataKey)),
      }}
      referenceLines={highlight ? [{ x: label(highlight), color: 'gray.5' }] : undefined}
    />
  )
}
