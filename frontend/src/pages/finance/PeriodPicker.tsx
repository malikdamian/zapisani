import { ActionIcon, Group, SegmentedControl } from '@mantine/core'
import { type DatesRangeValue, MonthPickerInput, YearPickerInput } from '@mantine/dates'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { MonthSwitcher } from './MonthSwitcher'
import {
  changeKind,
  MAX_MONTHS,
  monthCount,
  monthPeriod,
  type Period,
  type PeriodKind,
  yearPeriod,
} from './period'
import { IconChevronLeft, IconChevronRight } from '@tabler/icons-react'

const KINDS: PeriodKind[] = ['month', 'year', 'range']

type Props = { period: Period; onChange: (period: Period) => void }

export function PeriodPicker({ period, onChange }: Props) {
  const { t } = useTranslation()

  return (
    <Group gap="sm" align="flex-start">
      <SegmentedControl
        aria-label={t('finance.dashboard.period.kind')}
        value={period.kind}
        onChange={(kind) => onChange(changeKind(period, kind as PeriodKind))}
        data={KINDS.map((kind) => ({ value: kind, label: t(`finance.dashboard.period.${kind}`) }))}
      />
      {period.kind === 'month' && (
        <MonthSwitcher month={period.start} onChange={(month) => onChange(monthPeriod(month))} />
      )}
      {period.kind === 'year' && (
        <YearSwitcher
          year={period.start.slice(0, 4)}
          onChange={(year) => onChange(yearPeriod(year))}
        />
      )}
      {period.kind === 'range' && (
        // Remounted for a new period, so a half-picked range starts again from it.
        <RangePicker key={`${period.start}:${period.end}`} period={period} onChange={onChange} />
      )}
    </Group>
  )
}

function YearSwitcher({ year, onChange }: { year: string; onChange: (year: string) => void }) {
  const { t } = useTranslation()
  const shift = (by: number) => onChange(String(Number(year) + by))

  return (
    <Group gap={4} wrap="nowrap">
      <ActionIcon
        variant="default"
        size="input-sm"
        onClick={() => shift(-1)}
        aria-label={t('finance.dashboard.period.previousYear')}
      >
        <IconChevronLeft size={16} />
      </ActionIcon>
      <YearPickerInput
        aria-label={t('finance.dashboard.period.yearLabel')}
        value={`${year}-01-01`}
        onChange={(value) => value && onChange(value.slice(0, 4))}
        w={100}
        styles={{ input: { textAlign: 'center' } }}
      />
      <ActionIcon
        variant="default"
        size="input-sm"
        onClick={() => shift(1)}
        aria-label={t('finance.dashboard.period.nextYear')}
      >
        <IconChevronRight size={16} />
      </ActionIcon>
    </Group>
  )
}

function RangePicker({ period, onChange }: Props) {
  const { t } = useTranslation()
  const [value, setValue] = useState<DatesRangeValue<string>>([
    `${period.start}-01`,
    `${period.end}-01`,
  ])
  const [error, setError] = useState<string>()

  const pick = (next: DatesRangeValue<string>) => {
    setValue(next)
    const [from, to] = next
    if (!from || !to) return
    const start = from.slice(0, 7)
    const end = to.slice(0, 7)
    if (monthCount(start, end) > MAX_MONTHS) {
      setError(t('finance.dashboard.period.tooLong', { count: MAX_MONTHS }))
      return
    }
    setError(undefined)
    onChange({ kind: 'range', start, end })
  }

  return (
    <MonthPickerInput
      type="range"
      aria-label={t('finance.dashboard.period.rangeLabel')}
      valueFormat="MMM YYYY"
      value={value}
      onChange={pick}
      error={error}
      miw={220}
    />
  )
}
