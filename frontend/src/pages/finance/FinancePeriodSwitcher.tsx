import { Button } from '@mantine/core'
import { IconX } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'

import { formatMonthRange } from '../../lib/format'
import { MonthSwitcher } from './MonthSwitcher'
import { monthIn, monthPeriod } from './period'
import { PeriodPicker } from './PeriodPicker'
import { type FinanceTabKey, financeTabs } from './tabs'
import { useFinancePeriod } from './usePeriod'

/** The module's period, in the same place on every tab that has one. */
export function FinancePeriodSwitcher({ tab }: { tab: FinanceTabKey }) {
  const { t } = useTranslation()
  const mode = financeTabs[tab].period
  const [period, setPeriod] = useFinancePeriod(mode ?? 'any')

  if (!mode) return null
  if (tab === 'dashboard') return <PeriodPicker period={period} onChange={setPeriod} />
  if (period.kind !== 'month') {
    // Koszty shows a year or a range from the dashboard's links; this goes back to one month.
    return (
      <Button
        variant="light"
        rightSection={<IconX size={16} />}
        onClick={() => setPeriod(monthPeriod(monthIn(period)))}
        title={t('finance.expenses.filters.oneMonth')}
      >
        {formatMonthRange(period.start, period.end)}
      </Button>
    )
  }
  return <MonthSwitcher month={period.start} onChange={(month) => setPeriod(monthPeriod(month))} />
}
