import { ActionIcon, Group } from '@mantine/core'
import { MonthPickerInput } from '@mantine/dates'
import { useTranslation } from 'react-i18next'

import { shiftMonth } from './month'
import { IconChevronLeft, IconChevronRight } from '@tabler/icons-react'

type Props = { month: string; onChange: (month: string) => void }

/** The month, with buttons for the previous and next one and a picker in the middle. */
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
        <IconChevronLeft size={16} />
      </ActionIcon>
      <MonthPickerInput
        aria-label={t('finance.month.label')}
        valueFormat="MMMM YYYY"
        value={`${month}-01`}
        onChange={(value) => value && onChange(value.slice(0, 7))}
        w={170}
        styles={{ input: { textAlign: 'center' } }}
      />
      <ActionIcon
        variant="default"
        size="input-sm"
        onClick={() => onChange(shiftMonth(month, 1))}
        aria-label={t('finance.month.next')}
      >
        <IconChevronRight size={16} />
      </ActionIcon>
    </Group>
  )
}
