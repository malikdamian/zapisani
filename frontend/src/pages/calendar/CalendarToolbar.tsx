import {
  ActionIcon,
  Box,
  Button,
  Checkbox,
  ColorSwatch,
  Group,
  Indicator,
  Menu,
  Modal,
  Popover,
  Radio,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  UnstyledButton,
} from '@mantine/core'
import { DatePicker, MonthPicker } from '@mantine/dates'
import {
  IconCheck,
  IconChevronDown,
  IconChevronLeft,
  IconChevronRight,
  IconFilter,
  IconDots,
  IconHelp,
  IconLayoutSidebarRightCollapse,
  IconLayoutSidebarRightExpand,
  IconLock,
  IconUsers,
} from '@tabler/icons-react'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { StaffMember } from '../../api/generated/model'
import {
  formatDayHeading,
  formatDayRange,
  formatMonthTitle,
  formatShortWeek,
} from '../../lib/format'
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
const PERSON_WIDTH_TABLET = 160

type Props = {
  date: Date
  onDate: (date: Date) => void
  prefs: CalendarPrefs
  onPrefs: (changes: Partial<CalendarPrefs>) => void
  people: readonly StaffMember[]
  /** The person of the week view. */
  person: number | undefined
  /** Whether the user sees everyone's visits; otherwise there is nobody to choose. */
  everyone: boolean
  /** One row on a tablet in portrait, with the rarer tools in a menu (UXR-2). */
  tablet: boolean
  /** Whether the user sees the visits' states, which the filter and the legend are about. */
  details: boolean
  bookable: boolean
  /** Absent when the user may not add blocks. */
  onBlock?: () => void
}

export function CalendarToolbar(props: Props) {
  const { date, onDate, prefs, onPrefs, people, person, everyone, tablet } = props
  const { details, bookable, onBlock } = props
  const { t } = useTranslation()
  const [first, last] = viewRange(date, prefs.view)
  const month = prefs.view === 'month'
  const title =
    prefs.view === 'day'
      ? formatDayHeading(first, dayjs(toCalendarTime(new Date())).format('YYYY-MM-DD'), {
          short: tablet,
        })
      : month
        ? formatMonthTitle(dayjs(date).format('YYYY-MM-DD'))
        : tablet
          ? formatShortWeek(first, last)
          : formatDayRange(first, last)
  const width = tablet ? PERSON_WIDTH_TABLET : PERSON_WIDTH
  const step = prefs.view === 'day' ? 'Day' : month ? 'Month' : 'Week'

  return (
    <Group justify="space-between" gap={tablet ? 'xs' : 'sm'} wrap={tablet ? 'nowrap' : 'wrap'}>
      {/* A long date is cut before the row wraps, which would push the grid down (UX-1). */}
      <Group gap="xs" wrap="nowrap" style={{ flex: tablet ? 1 : '1 1 380px', minWidth: 0 }}>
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
        <DateButton
          title={title}
          date={date}
          month={month}
          size={tablet ? 'lg' : 'xl'}
          onDate={onDate}
        />
      </Group>
      <Group gap={tablet ? 'xs' : 'sm'} justify="flex-end" wrap="nowrap" style={{ flex: 'none' }}>
        {everyone && prefs.view === 'day' && (
          <PeopleFilter people={people} prefs={prefs} onPrefs={onPrefs} short={tablet} />
        )}
        {everyone && prefs.view === 'week' && (
          <WeekPerson people={people} person={person} onPrefs={onPrefs} width={width} />
        )}
        {everyone && month && (
          <MonthPeople people={people} prefs={prefs} onPrefs={onPrefs} width={width} />
        )}
        {!month && !tablet && details && (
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
        {tablet && !month && (details || onBlock) && (
          <MoreTools
            prefs={prefs}
            onPrefs={onPrefs}
            details={details}
            bookable={bookable}
            onBlock={onBlock}
          />
        )}
      </Group>
    </Group>
  )
}

type MoreToolsProps = Pick<Props, 'prefs' | 'onPrefs' | 'details' | 'bookable' | 'onBlock'>

/** What the laptop has as buttons of their own: a block, the status filter and the legend. */
function MoreTools({ prefs, onPrefs, details, bookable, onBlock }: MoreToolsProps) {
  const { t } = useTranslation()
  const [legend, setLegend] = useState(false)
  const filtered = details && prefs.filter !== 'all'
  return (
    <>
      <Menu position="bottom-end" withinPortal>
        <Menu.Target>
          <Indicator disabled={!filtered} size={10} offset={3}>
            <ActionIcon
              variant="default"
              size="lg"
              aria-label={
                filtered
                  ? t('calendar.filter.active', { filter: t(`calendar.filters.${prefs.filter}`) })
                  : t('calendar.moreTools')
              }
            >
              <IconDots size={16} />
            </ActionIcon>
          </Indicator>
        </Menu.Target>
        <Menu.Dropdown>
          {onBlock && (
            <Menu.Item leftSection={<IconLock size={16} />} onClick={onBlock}>
              {t('blocks.add')}
            </Menu.Item>
          )}
          {details && (
            <>
              {onBlock && <Menu.Divider />}
              <Menu.Label>{t('calendar.filter.label')}</Menu.Label>
              {STATUS_FILTERS.map((item) => (
                <Menu.Item
                  key={item}
                  role="menuitemradio"
                  aria-checked={item === prefs.filter}
                  rightSection={item === prefs.filter ? <IconCheck size={16} /> : undefined}
                  onClick={() => onPrefs({ filter: item })}
                >
                  {t(`calendar.filters.${item}`)}
                </Menu.Item>
              ))}
              <Menu.Divider />
              <Menu.Item leftSection={<IconHelp size={16} />} onClick={() => setLegend(true)}>
                {t('calendar.legend.open')}
              </Menu.Item>
            </>
          )}
        </Menu.Dropdown>
      </Menu>
      <Modal opened={legend} onClose={() => setLegend(false)} title={t('calendar.legend.help')}>
        <LegendContent bookable={bookable} />
      </Modal>
    </>
  )
}

type PickerProps = {
  people: readonly StaffMember[]
  prefs: CalendarPrefs
  onPrefs: (changes: Partial<CalendarPrefs>) => void
}

/** Who the day view shows: everyone by default; the user can hide people (FIX-1). */
function PeopleFilter({ people, prefs, onPrefs, short }: PickerProps & { short: boolean }) {
  const { t } = useTranslation()
  const shown = people.filter((item) => !prefs.hidden.includes(item.id))
  const label =
    shown.length === people.length
      ? t(short ? 'calendar.peopleFilter.short' : 'calendar.peopleFilter.all')
      : t(short ? 'calendar.peopleFilter.shortSome' : 'calendar.peopleFilter.some', {
          count: shown.length,
          total: people.length,
        })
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

type WeekPersonProps = Omit<PickerProps, 'prefs'> & { person: number | undefined; width: number }

function WeekPerson({ people, person, onPrefs, width }: WeekPersonProps) {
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
      w={width}
    />
  )
}

function MonthPeople({ people, prefs, onPrefs, width }: PickerProps & { width: number }) {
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
      w={width}
    />
  )
}

type DateButtonProps = {
  title: string
  date: Date
  month: boolean
  size: 'lg' | 'xl'
  onDate: (date: Date) => void
}

/** The shown day, week or month; a click picks another one, so the right column can stay hidden. */
function DateButton({ title, date, month, size, onDate }: DateButtonProps) {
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
          data-touch
          ml={4}
          style={{ minWidth: 0 }}
          aria-label={t('calendar.pickDate', { date: title })}
          onClick={() => setOpened((current) => !current)}
        >
          <Group gap={4} wrap="nowrap">
            <Text fw={700} size={size} lh={1.2} truncate>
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
    <Popover position="bottom-end" width={540} withArrow shadow="md">
      <Popover.Target>
        <ActionIcon variant="default" size="lg" aria-label={t('calendar.legend.open')}>
          <IconHelp size={16} />
        </ActionIcon>
      </Popover.Target>
      <Popover.Dropdown>
        <LegendContent bookable={bookable} />
      </Popover.Dropdown>
    </Popover>
  )
}

function LegendContent({ bookable }: { bookable: boolean }) {
  const { t } = useTranslation()
  return (
    <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="lg">
      <div>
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
        {bookable && (
          <Text size="xs" c="dimmed" mt="xs">
            {t('move.hint')}
          </Text>
        )}
      </div>
      <div>
        <Text size="sm" fw={600} mb="xs">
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
      </div>
    </SimpleGrid>
  )
}
