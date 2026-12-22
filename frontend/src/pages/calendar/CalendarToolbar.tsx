import {
  ActionIcon,
  Box,
  Button,
  ColorSwatch,
  Group,
  Popover,
  SegmentedControl,
  Select,
  Stack,
  Switch,
  Text,
} from '@mantine/core'
import { IconChevronLeft, IconChevronRight, IconHelp } from '@tabler/icons-react'
import dayjs from 'dayjs'
import { useTranslation } from 'react-i18next'

import type { StaffMember } from '../../api/generated/model'
import { formatDayRange, formatDayTitle, formatMonthTitle } from '../../lib/format'
import {
  type CalendarPrefs,
  type CalendarView,
  shiftDate,
  staffName,
  STATUS_FILTERS,
  type StatusFilter,
  toCalendarTime,
  viewRange,
} from './calendar'

const LEGEND = [
  ['scheduled', 'blue'],
  ['confirmed', 'green'],
  ['completed', 'gray'],
  ['cancelled', 'red'],
] as const

type Props = {
  date: Date
  onDate: (date: Date) => void
  prefs: CalendarPrefs
  onPrefs: (changes: Partial<CalendarPrefs>) => void
  people: readonly StaffMember[]
  /** The person of the week view. */
  person: number | undefined
  bookable: boolean
}

export function CalendarToolbar(props: Props) {
  const { date, onDate, prefs, onPrefs, people, person, bookable } = props
  const { t } = useTranslation()
  const [first, last] = viewRange(date, prefs.view)
  const month = prefs.view === 'month'
  const title =
    prefs.view === 'day'
      ? formatDayTitle(first)
      : month
        ? formatMonthTitle(dayjs(date).format('YYYY-MM-DD'))
        : formatDayRange(first, last)
  const step = prefs.view === 'day' ? 'Day' : month ? 'Month' : 'Week'
  const shown = people.find((item) => item.id === person)
  // A person who left the list shows everyone, as the month view does.
  const monthPerson = people.some((item) => item.id === prefs.monthPerson)
    ? prefs.monthPerson
    : null

  return (
    <Group justify="space-between" gap="sm">
      <Group gap="xs" wrap={month ? 'wrap' : 'nowrap'}>
        <ActionIcon
          variant="default"
          size="lg"
          aria-label={t(`calendar.previous${step}`)}
          onClick={() => onDate(shiftDate(date, prefs.view, -1))}
        >
          <IconChevronLeft size={16} />
        </ActionIcon>
        <Button variant="default" onClick={() => onDate(toCalendarTime(new Date()))}>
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
            leftSection={
              shown && <ColorSwatch color={shown.color ?? '#E9ECEF'} size={14} withShadow={false} />
            }
            styles={{
              input: {
                fontWeight: 600,
                borderColor: 'var(--mantine-color-brand-7)',
                borderWidth: 2,
              },
            }}
            ml="sm"
            w={220}
          />
        )}
        {month && (
          <Group gap={6} ml="sm" role="group" aria-label={t('calendar.monthView.people')}>
            {[null, ...people.map((item) => item.id)].map((id) => {
              const item = people.find((row) => row.id === id)
              const picked = monthPerson === id
              return (
                <Button
                  key={id ?? 'everyone'}
                  size="compact-sm"
                  radius="xl"
                  variant={picked ? 'light' : 'default'}
                  aria-pressed={picked}
                  leftSection={
                    <ColorSwatch
                      color={item ? (item.color ?? '#E9ECEF') : 'var(--mantine-color-brand-7)'}
                      size={9}
                      withShadow={false}
                    />
                  }
                  onClick={() => onPrefs({ monthPerson: id })}
                >
                  {item ? staffName(item) : t('calendar.monthView.everyone')}
                </Button>
              )
            })}
          </Group>
        )}
      </Group>
      <Group gap="sm">
        <SegmentedControl
          value={prefs.view}
          onChange={(value) => onPrefs({ view: value as CalendarView })}
          data={[
            { value: 'day', label: t('calendar.day') },
            { value: 'week', label: t('calendar.week') },
            { value: 'month', label: t('calendar.month') },
          ]}
        />
        {!month && (
          <SegmentedControl
            value={prefs.filter}
            onChange={(value) => onPrefs({ filter: value as StatusFilter })}
            data={STATUS_FILTERS.map((filter) => ({
              value: filter,
              label: t(`calendar.filters.${filter}`),
            }))}
          />
        )}
        {prefs.view === 'day' && (
          <Switch
            label={t('calendar.showEveryone')}
            checked={prefs.showEveryone}
            onChange={(event) => onPrefs({ showEveryone: event.currentTarget.checked })}
          />
        )}
        {!month && (
          <Popover position="bottom-end" width={280} withArrow shadow="md">
            <Popover.Target>
              <ActionIcon variant="default" size="lg" aria-label={t('calendar.legend.open')}>
                <IconHelp size={16} />
              </ActionIcon>
            </Popover.Target>
            <Popover.Dropdown>
              <Text size="sm" fw={600} mb="xs">
                {t('calendar.legend.title')}
              </Text>
              <Stack gap={6}>
                {LEGEND.map(([status, color]) => (
                  <Group key={status} gap="xs" wrap="nowrap">
                    <Box
                      w={12}
                      h={12}
                      bg={`${color}.6`}
                      style={{ borderRadius: 3, flex: 'none' }}
                    />
                    <Text size="sm">{t(`calendar.legend.${status}`)}</Text>
                  </Group>
                ))}
              </Stack>
              <Text size="xs" c="dimmed" mt="sm">
                {t(bookable ? 'calendar.legend.hintBook' : 'calendar.legend.hint')}
              </Text>
            </Popover.Dropdown>
          </Popover>
        )}
      </Group>
    </Group>
  )
}
