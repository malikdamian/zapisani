import {
  Alert,
  Button,
  Center,
  Group,
  Loader,
  Paper,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  Title,
} from '@mantine/core'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'

import { useDownload } from '../../../api/download'
import {
  getFinanceDashboardYearSummaryRetrieveUrl,
  useFinanceDashboardMonthlyRetrieve,
  useFinanceDashboardSummaryRetrieve,
} from '../../../api/generated/finance/finance'
import { useCurrentUser } from '../../../auth/useMe'
import { formatMonthRange } from '../../../lib/format'
import { DashboardChart } from './DashboardChart'
import { ExpenseBreakdown, RevenueBreakdown } from './DashboardBreakdowns'
import { DashboardTiles } from './DashboardTiles'
import { visibleMonths } from './chart'
import { chartPeriod, exportYear, parsePeriod, periodToSearchParams } from './period'
import { PeriodPicker } from './PeriodPicker'

export function DashboardPage() {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()
  const period = parsePeriod(params)
  const chart = chartPeriod(period)
  const summary = useFinanceDashboardSummaryRetrieve({ start: period.start, end: period.end })
  const monthly = useFinanceDashboardMonthlyRetrieve({ start: chart.start, end: chart.end })
  const [compare, setCompare] = useState(false)
  const canExport = useCurrentUser().permissions.includes('export_data')
  const download = useDownload()
  const year = exportYear(period)
  // A chosen range is shown as it is; a month or a year skip the empty months around the entries.
  const months =
    monthly.data &&
    (period.kind === 'range'
      ? monthly.data.months
      : visibleMonths(monthly.data.months, {
          compare,
          keep: period.kind === 'month' ? period.start : undefined,
        }))

  return (
    <Stack gap="lg">
      <Group justify="space-between" align="flex-start">
        <PeriodPicker
          period={period}
          onChange={(next) => setParams(periodToSearchParams(next), { replace: true })}
        />
        {canExport && (
          <Button
            variant="default"
            loading={download.isPending}
            onClick={() => download.mutate(getFinanceDashboardYearSummaryRetrieveUrl({ year }))}
          >
            {t('finance.dashboard.exportYear', { year })}
          </Button>
        )}
      </Group>

      {summary.isError || monthly.isError ? (
        <Alert color="red">
          <Group justify="space-between">
            {t('finance.dashboard.loadFailed')}
            <Button
              variant="white"
              color="red"
              size="xs"
              onClick={() => void Promise.all([summary.refetch(), monthly.refetch()])}
            >
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      ) : summary.isPending ? (
        <Center p="xl">
          <Loader />
        </Center>
      ) : (
        <>
          {!summary.data.includes_staff_costs && (
            <Alert color="blue" variant="light">
              {t('finance.dashboard.noStaffCosts')}
            </Alert>
          )}
          <DashboardTiles summary={summary.data} />
          <Paper withBorder p="md" radius="md">
            <Group justify="space-between" mb="md">
              <Stack gap={0}>
                <Title order={2} size="h4">
                  {t('finance.dashboard.chart.title')}
                </Title>
                <Text size="sm" c="dimmed">
                  {months?.length
                    ? formatMonthRange(months[0].month, months[months.length - 1].month)
                    : formatMonthRange(chart.start, chart.end)}
                </Text>
              </Stack>
              <Switch
                label={t('finance.dashboard.chart.compare')}
                checked={compare}
                onChange={(event) => setCompare(event.currentTarget.checked)}
              />
            </Group>
            {months ? (
              <DashboardChart
                months={months}
                compare={compare}
                highlight={period.kind === 'month' ? period.start : undefined}
              />
            ) : (
              <Center h={320}>
                <Loader />
              </Center>
            )}
          </Paper>
          <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
            <ExpenseBreakdown summary={summary.data} period={period} />
            <RevenueBreakdown summary={summary.data} />
          </SimpleGrid>
        </>
      )}
    </Stack>
  )
}
