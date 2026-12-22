import {
  ActionIcon,
  Box,
  Button,
  Checkbox,
  ColorSwatch,
  Group,
  Popover,
  SegmentedControl,
  Select,
  Stack,
  Text,
} from '@mantine/core'
import {
  IconChevronLeft,
  IconChevronRight,
  IconHelp,
  IconLayoutSidebarRightCollapse,
  IconLayoutSidebarRightExpand,
  IconUsers,
} from '@tabler/icons-react'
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
  ['scheduled', 'blue.6'],
  ['confirmed', 'green.6'],
  ['completed', 'gray.6'],
  ['cancelled', 'red.1'],
  ['noShow', 'red.7'],
] as const
const NO_COLOR = '#E9ECEF'
// The person controls of the day and the week view share one width, so switching the view moves
// nothing else in the toolbar (FIX-1).
const PERSON_WIDTH = 220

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
        <Text fw={700} size="xl" ml="xs" lh={1.2}>
          {title}
        </Text>
      </Group>
      <Group gap="sm" justify="flex-end">
        {prefs.view === 'day' && <PeopleFilter people={people} prefs={prefs} onPrefs={onPrefs} />}
        {prefs.view === 'week' && <WeekPerson people={people} person={person} onPrefs={onPrefs} />}
        {month && <MonthPeople people={people} prefs={prefs} onPrefs={onPrefs} />}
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
                    <Box w={12} h={12} bg={color} style={{ borderRadius: 3, flex: 'none' }} />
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
          <ActionIcon
            variant="default"
            size="lg"
            visibleFrom="lg"
            aria-label={t(prefs.sidePanel ? 'calendar.hideSide' : 'calendar.showSide')}
            aria-pressed={prefs.sidePanel}
            onClick={() => onPrefs({ sidePanel: !prefs.sidePanel })}
          >
            {prefs.sidePanel ? (
              <IconLayoutSidebarRightCollapse size={16} />
            ) : (
              <IconLayoutSidebarRightExpand size={16} />
            )}
          </ActionIcon>
        )}
      </Group>
    </Group>
  )
}

type PickerProps = {
  people: readonly StaffMember[]
  prefs: CalendarPrefs
  onPrefs: (changes: Partial<CalendarPrefs>) => void
}

/** Who the day view shows: everyone by default; the user can hide people (FIX-1). */
function PeopleFilter({ people, prefs, onPrefs }: PickerProps) {
  const { t } = useTranslation()
  const shown = people.filter((item) => !prefs.hidden.includes(item.id))
  const label =
    shown.length === people.length
      ? t('calendar.peopleFilter.all')
      : t('calendar.peopleFilter.some', { count: shown.length, total: people.length })
  return (
    <Popover position="bottom-end" width={260} withArrow shadow="md">
      <Popover.Target>
        <Button
          variant="default"
          w={PERSON_WIDTH}
          leftSection={<IconUsers size={16} />}
          styles={{ inner: { justifyContent: 'flex-start' } }}
        >
          {label}
        </Button>
      </Popover.Target>
      <Popover.Dropdown>
        <Checkbox.Group
          label={t('calendar.peopleFilter.label')}
          value={shown.map((item) => String(item.id))}
          onChange={(values) =>
            onPrefs({
              hidden: people.map((item) => item.id).filter((id) => !values.includes(String(id))),
            })
          }
        >
          <Stack gap={6} mt="xs">
            {people.map((item) => (
              <Checkbox
                key={item.id}
                value={String(item.id)}
                label={
                  <Group gap={6} wrap="nowrap">
                    <ColorSwatch color={item.color ?? NO_COLOR} size={10} withShadow={false} />
                    {staffName(item)}
                  </Group>
                }
              />
            ))}
          </Stack>
        </Checkbox.Group>
        {prefs.hidden.length > 0 && (
          <Button
            variant="subtle"
            size="compact-sm"
            mt="sm"
            onClick={() => onPrefs({ hidden: [] })}
          >
            {t('calendar.peopleFilter.showAll')}
          </Button>
        )}
      </Popover.Dropdown>
    </Popover>
  )
}

type WeekPersonProps = Omit<PickerProps, 'prefs'> & { person: number | undefined }

function WeekPerson({ people, person, onPrefs }: WeekPersonProps) {
  const { t } = useTranslation()
  const shown = people.find((item) => item.id === person)
  return (
    <Select
      aria-label={t('calendar.person')}
      data={people.map((item) => ({ value: String(item.id), label: staffName(item) }))}
      value={person === undefined ? null : String(person)}
      onChange={(value) => value && onPrefs({ person: Number(value) })}
      allowDeselect={false}
      leftSection={
        shown && <ColorSwatch color={shown.color ?? NO_COLOR} size={14} withShadow={false} />
      }
      styles={{
        input: { fontWeight: 600, borderColor: 'var(--mantine-color-brand-7)', borderWidth: 2 },
      }}
      w={PERSON_WIDTH}
    />
  )
}

function MonthPeople({ people, prefs, onPrefs }: PickerProps) {
  const { t } = useTranslation()
  // A person who left the list shows everyone, as the month view does.
  const monthPerson = people.some((item) => item.id === prefs.monthPerson)
    ? prefs.monthPerson
    : null
  return (
    <Group gap={6} role="group" aria-label={t('calendar.monthView.people')}>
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
                color={item ? (item.color ?? NO_COLOR) : 'var(--mantine-color-brand-7)'}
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
  )
}
