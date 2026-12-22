import {
  ActionIcon,
  Box,
  Button,
  Checkbox,
  ColorSwatch,
  Group,
  Popover,
  Radio,
  SegmentedControl,
  Select,
  Stack,
  Text,
  UnstyledButton,
} from '@mantine/core'
import { DatePicker, MonthPicker } from '@mantine/dates'
import {
  IconChevronDown,
  IconChevronLeft,
  IconChevronRight,
  IconFilter,
  IconHelp,
  IconLayoutSidebarRightCollapse,
  IconLayoutSidebarRightExpand,
  IconUsers,
} from '@tabler/icons-react'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { StaffMember } from '../../api/generated/model'
import { formatDayHeading, formatDayRange, formatMonthTitle } from '../../lib/format'
import {
  type CalendarPrefs,
  type CalendarView,
  shiftDate,
  staffName,
  STATUS_FILTERS,
  type StatusFilter,
  TILE_ICONS,
  toCalendarTime,
  viewRange,
} from './calendar'
import { VisitIcon } from './VisitIcons'

const LEGEND = [
  ['scheduled', 'blue.6'],
  ['confirmed', 'green.6'],
  ['completed', 'gray.6'],
  ['cancelled', 'red.1'],
  ['noShow', 'red.7'],
] as const
const NO_COLOR = '#E9ECEF'
// The month view's choice of the whole team; ids are numbers.
const EVERYONE = 'everyone'
// Room for a long name. The person control comes first on the right side, so its width moves
// nothing after it when the view changes (FIX-1).
const PERSON_WIDTH = 220

type Props = {
  date: Date
  onDate: (date: Date) => void
  prefs: CalendarPrefs
  onPrefs: (changes: Partial<CalendarPrefs>) => void
  people: readonly StaffMember[]
  /** The person of the week view. */
  person: number | undefined
}

export function CalendarToolbar(props: Props) {
  const { date, onDate, prefs, onPrefs, people, person } = props
  const { t } = useTranslation()
  const [first, last] = viewRange(date, prefs.view)
  const month = prefs.view === 'month'
  const title =
    prefs.view === 'day'
      ? formatDayHeading(first, dayjs(toCalendarTime(new Date())).format('YYYY-MM-DD'))
      : month
        ? formatMonthTitle(dayjs(date).format('YYYY-MM-DD'))
        : formatDayRange(first, last)
  const step = prefs.view === 'day' ? 'Day' : month ? 'Month' : 'Week'

  return (
    <Group justify="space-between" gap="sm">
      {/* A long date is cut before the row wraps, which would push the grid down (UX-1). */}
      <Group gap="xs" wrap="nowrap" style={{ flex: '1 1 400px', minWidth: 0 }}>
        <ActionIcon
          variant="default"
          size="lg"
          style={{ flex: 'none' }}
          aria-label={t(`calendar.previous${step}`)}
          onClick={() => onDate(shiftDate(date, prefs.view, -1))}
        >
          <IconChevronLeft size={16} />
        </ActionIcon>
        <Button
          variant="default"
          style={{ flex: 'none' }}
          onClick={() => onDate(toCalendarTime(new Date()))}
        >
          {t('calendar.today')}
        </Button>
        <ActionIcon
          variant="default"
          size="lg"
          style={{ flex: 'none' }}
          aria-label={t(`calendar.next${step}`)}
          onClick={() => onDate(shiftDate(date, prefs.view, 1))}
        >
          <IconChevronRight size={16} />
        </ActionIcon>
        <DateButton title={title} date={date} month={month} onDate={onDate} />
      </Group>
      <Group gap="sm" justify="flex-end" wrap="nowrap">
        {prefs.view === 'day' && <PeopleFilter people={people} prefs={prefs} onPrefs={onPrefs} />}
        {prefs.view === 'week' && <WeekPerson people={people} person={person} onPrefs={onPrefs} />}
        {month && <MonthPeople people={people} prefs={prefs} onPrefs={onPrefs} />}
        {!month && (
          <StatusFilterButton filter={prefs.filter} onChange={(filter) => onPrefs({ filter })} />
        )}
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
        {/* Last, so it stays in its place when a view hides the controls before it (FIX-1). */}
        <SegmentedControl
          value={prefs.view}
          onChange={(value) => onPrefs({ view: value as CalendarView })}
          data={[
            { value: 'day', label: t('calendar.day') },
            { value: 'week', label: t('calendar.week') },
            { value: 'month', label: t('calendar.month') },
          ]}
        />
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
        <Button variant="default" leftSection={<IconUsers size={16} />}>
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
  const shown = people.find((item) => item.id === prefs.monthPerson)
  return (
    <Select
      aria-label={t('calendar.monthView.people')}
      data={[
        { value: EVERYONE, label: t('calendar.monthView.everyone') },
        ...people.map((item) => ({ value: String(item.id), label: staffName(item) })),
      ]}
      value={shown ? String(shown.id) : EVERYONE}
      onChange={(value) => onPrefs({ monthPerson: value === EVERYONE ? null : Number(value) })}
      allowDeselect={false}
      leftSection={
        shown ? (
          <ColorSwatch color={shown.color ?? NO_COLOR} size={14} withShadow={false} />
        ) : (
          <IconUsers size={16} />
        )
      }
      w={PERSON_WIDTH}
    />
  )
}

type DateButtonProps = {
  title: string
  date: Date
  month: boolean
  onDate: (date: Date) => void
}

/** The shown day, week or month; a click picks another one, so the right column can stay hidden. */
function DateButton({ title, date, month, onDate }: DateButtonProps) {
  const { t } = useTranslation()
  const [opened, setOpened] = useState(false)
  const value = dayjs(date).format('YYYY-MM-DD')
  const pick = (picked: string | null) => {
    if (picked) onDate(dayjs(picked).toDate())
    setOpened(false)
  }
  return (
    <Popover opened={opened} onChange={setOpened} position="bottom-start" withArrow shadow="md">
      <Popover.Target>
        <UnstyledButton
          ml={4}
          style={{ minWidth: 0 }}
          aria-label={t('calendar.pickDate', { date: title })}
          onClick={() => setOpened((current) => !current)}
        >
          <Group gap={4} wrap="nowrap">
            <Text fw={700} size="xl" lh={1.2} truncate>
              {title}
            </Text>
            <IconChevronDown size={16} style={{ flex: 'none' }} />
          </Group>
        </UnstyledButton>
      </Popover.Target>
      <Popover.Dropdown>
        {month ? (
          <MonthPicker value={value} defaultDate={value} onChange={pick} />
        ) : (
          <DatePicker value={value} defaultDate={value} onChange={pick} />
        )}
      </Popover.Dropdown>
    </Popover>
  )
}

type StatusFilterProps = { filter: StatusFilter; onChange: (filter: StatusFilter) => void }

/** The status filter; the button names and colours a filter that hides visits. */
function StatusFilterButton({ filter, onChange }: StatusFilterProps) {
  const { t } = useTranslation()
  const active = filter !== 'all'
  return (
    <Popover position="bottom-end" width={220} withArrow shadow="md">
      <Popover.Target>
        <Button
          variant={active ? 'light' : 'default'}
          leftSection={<IconFilter size={16} />}
          aria-label={
            active
              ? t('calendar.filter.active', { filter: t(`calendar.filters.${filter}`) })
              : undefined
          }
        >
          {active ? t(`calendar.filters.${filter}`) : t('calendar.filter.button')}
        </Button>
      </Popover.Target>
      <Popover.Dropdown>
        <Radio.Group
          label={t('calendar.filter.label')}
          value={filter}
          onChange={(value) => onChange(value as StatusFilter)}
        >
          <Stack gap={6} mt="xs">
            {STATUS_FILTERS.map((item) => (
              <Radio key={item} value={item} label={t(`calendar.filters.${item}`)} />
            ))}
          </Stack>
        </Radio.Group>
      </Popover.Dropdown>
    </Popover>
  )
}

/** "?": the status colours and how the grid works. */
export function CalendarLegend({ bookable }: { bookable: boolean }) {
  const { t } = useTranslation()
  return (
    <Popover position="bottom-end" width={300} withArrow shadow="md">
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
        <Text size="sm" fw={600} mt="sm" mb="xs">
          {t('calendar.icons.title')}
        </Text>
        <Stack gap={6}>
          {TILE_ICONS.map((icon) => (
            <Group key={icon} gap="xs" wrap="nowrap">
              <VisitIcon name={icon} named={false} />
              <Text size="sm">{t(`calendar.icons.${icon}`)}</Text>
            </Group>
          ))}
        </Stack>
        <Text size="xs" c="dimmed" mt="sm">
          {t(bookable ? 'calendar.legend.hintBook' : 'calendar.legend.hint')}
        </Text>
        {bookable && (
          <Text size="xs" c="dimmed" mt="xs">
            {t('move.hint')}
          </Text>
        )}
      </Popover.Dropdown>
    </Popover>
  )
}
