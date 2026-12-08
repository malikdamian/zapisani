import { ActionIcon, Group } from '@mantine/core'
import { MonthPickerInput } from '@mantine/dates'
import { useTranslation } from 'react-i18next'

import { shiftMonth } from './month'

type Props = { month: string; onChange: (month: string) => void }

/** ← month →, with a picker in the middle. */
export function MonthSwitcher({ month, onChange }: Props) {
  const { t } = useTranslation()
  return (
    <Group gap={4} wrap="nowrap">
      <ActionIcon
        variant="default"
        size="input-sm"
        onClick={() => onChange(shiftMonth(month, -1))}
        aria-label={t('finance.month.previous')}
      >
        ←
      </ActionIcon>
      <MonthPickerInput
        aria-label={t('finance.month.label')}
        valueFormat="MMMM YYYY"
        value={`${month}-01`}
        onChange={(value) => value && onChange(value.slice(0, 7))}
        w={170}
      />
      <ActionIcon
        variant="default"
        size="input-sm"
        onClick={() => onChange(shiftMonth(month, 1))}
        aria-label={t('finance.month.next')}
      >
        →
      </ActionIcon>
    </Group>
  )
}
