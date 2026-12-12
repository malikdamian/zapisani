import { ActionIcon, Button, Group, SegmentedControl, Select, Switch, Text } from '@mantine/core'
import { IconChevronLeft, IconChevronRight } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'

import type { StaffMember } from '../../api/generated/model'
import { formatDayRange, formatLongDay } from '../../lib/format'
import {
  type CalendarPrefs,
  type CalendarView,
  shiftDate,
  staffName,
  STATUS_FILTERS,
  type StatusFilter,
  viewRange,
} from './calendar'

type Props = {
  date: Date
  onDate: (date: Date) => void
  prefs: CalendarPrefs
  onPrefs: (changes: Partial<CalendarPrefs>) => void
  people: readonly StaffMember[]
  /** The person of the week view. */
  person: number | undefined
}

export function CalendarToolbar({ date, onDate, prefs, onPrefs, people, person }: Props) {
  const { t } = useTranslation()
  const [first, last] = viewRange(date, prefs.view)
  const day = formatLongDay(first)
  const title =
    prefs.view === 'day' ? day.charAt(0).toUpperCase() + day.slice(1) : formatDayRange(first, last)
  const step = prefs.view === 'day' ? 'Day' : 'Week'

  return (
    <Group justify="space-between" gap="sm">
      <Group gap="xs" wrap="nowrap">
        <ActionIcon
          variant="default"
          size="lg"
          aria-label={t(`calendar.previous${step}`)}
          onClick={() => onDate(shiftDate(date, prefs.view, -1))}
        >
          <IconChevronLeft size={16} />
        </ActionIcon>
        <Button variant="default" onClick={() => onDate(new Date())}>
          {t('calendar.today')}
        </Button>
        <ActionIcon
          variant="default"
          size="lg"
          aria-label={t(`calendar.next${step}`)}
          onClick={() => onDate(shiftDate(date, prefs.view, 1))}
        >
          <IconChevronRight size={16} />
        </ActionIcon>
        <Text fw={600} ml="xs">
          {title}
        </Text>
      </Group>
      <Group gap="sm">
        <SegmentedControl
          value={prefs.view}
          onChange={(value) => onPrefs({ view: value as CalendarView })}
          data={[
            { value: 'day', label: t('calendar.day') },
            { value: 'week', label: t('calendar.week') },
          ]}
        />
        {prefs.view === 'week' && (
          <Select
            aria-label={t('calendar.person')}
            data={people.map((item) => ({
              value: String(item.id),
              label: staffName(item),
            }))}
            value={person === undefined ? null : String(person)}
            onChange={(value) => value && onPrefs({ person: Number(value) })}
            allowDeselect={false}
            w={180}
          />
        )}
        <SegmentedControl
          value={prefs.filter}
          onChange={(value) => onPrefs({ filter: value as StatusFilter })}
          data={STATUS_FILTERS.map((filter) => ({
            value: filter,
            label: t(`calendar.filters.${filter}`),
          }))}
        />
        {prefs.view === 'day' && (
          <Switch
            label={t('calendar.showEveryone')}
            checked={prefs.showEveryone}
            onChange={(event) => onPrefs({ showEveryone: event.currentTarget.checked })}
          />
        )}
      </Group>
    </Group>
  )
}
