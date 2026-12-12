import 'react-big-calendar/lib/css/react-big-calendar.css'

import {
  Alert,
  Box,
  Button,
  Center,
  ColorSwatch,
  Group,
  Loader,
  Paper,
  Stack,
  Text,
  Title,
  Drawer,
} from '@mantine/core'
import { IconPlus } from '@tabler/icons-react'
import { DatePicker } from '@mantine/dates'
import { useMediaQuery } from '@mantine/hooks'
import { keepPreviousData } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { Calendar, dayjsLocalizer, type ResourceHeaderProps } from 'react-big-calendar'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'

import { useBookingsCalendarList } from '../../api/generated/bookings/bookings'
import { useSchedulingCalendarRetrieve } from '../../api/generated/scheduling/scheduling'
import { useServicesList } from '../../api/generated/services/services'
import { useStaffMembersList } from '../../api/generated/staff/staff'
import { useCurrentUser } from '../../auth/useMe'

import { clientName } from '../clients/clients'
import {
  type CalendarEvent,
  type CalendarPrefs,
  dayColumns,
  gridBounds,
  isOffTime,
  loadPrefs,
  personDay,
  savePrefs,
  startPerson,
  staffName,
  tileStyle,
  viewRange,
  visitCount,
  visitEvents,
} from './calendar'
import classes from './CalendarPage.module.css'
import { CalendarTabs } from './CalendarTabs'
import { CalendarToolbar } from './CalendarToolbar'
import { type VisitDraft, VisitModal } from './VisitModal'
import { PhoneDay } from './PhoneDay'
import { useCalendarSync } from './sync'
import { VisitPanel } from './VisitPanel'
import { VisitTile } from './VisitTile'
import { bookablePeople, canBook } from './visitForm'

const localizer = dayjsLocalizer(dayjs)
const NO_COLOR = '#E9ECEF'
const LEGEND = [
  ['scheduled', 'blue'],
  ['confirmed', 'green'],
  ['completed', 'gray'],
  ['cancelled', 'red'],
] as const

/** A column of the day view, with what its header shows. */
type PersonColumn = {
  id: number
  name: string
  color: string
  hours: string
  absent: boolean
  visits: number
}

/** Kalendarz (CAL-2): the salon's day with a column per person, or one person's week. */
export function CalendarPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  // A link may open a day and a visit: /calendar?date=2026-12-12&visit=42.
  const [params] = useSearchParams()
  const [date, setDate] = useState(() => linkedDate(params.get('date')))
  const [prefs, setPrefs] = useState(() => loadPrefs(me.id))
  const [draft, setDraft] = useState<VisitDraft | null>(null)
  const [selectedId, setSelectedId] = useState<number | null>(
    () => Number(params.get('visit')) || null,
  )
  const wide = useMediaQuery('(min-width: 75em)')
  const bookable = canBook(me)
  // The person picked since the page opened; until then whose day it starts on.
  const [chosen, setChosen] = useState<number | null>(null)
  const updatePrefs = (changes: Partial<CalendarPrefs>) => {
    if (changes.person != null) setChosen(changes.person)
    setPrefs((current) => {
      const next = { ...current, ...changes }
      savePrefs(me.id, next)
      return next
    })
  }
  // Below the tablet breakpoint the calendar is one person's day as a list (CAL-5).
  const phone = useMediaQuery('(max-width: 48em)') ?? false
  const view = phone ? 'day' : prefs.view
  const [start, end] = viewRange(date, view)
  const keep = { query: { placeholderData: keepPreviousData } }
  const schedule = useSchedulingCalendarRetrieve({ start, end }, keep)
  const bookings = useBookingsCalendarList({ start, end }, keep)
  const staff = useStaffMembersList()
  const services = useServicesList()

  const people = (staff.data ?? [])
    .filter((item) => item.is_active !== false && item.takes_bookings !== false)
    .sort((first, second) => first.position - second.position)
  const ids = people.map((item) => item.id)
  const works = (id: number) => personDay(schedule.data, id, start).hours.length > 0
  const person =
    chosen !== null && ids.includes(chosen) ? chosen : startPerson(ids, me, prefs.person, works)
  const visits = bookings.data ?? []
  useCalendarSync(bookings.data)
  const selected = visits.find((booking) => booking.id === selectedId)
  const panel = selected && (
    <VisitPanel
      booking={selected}
      onClose={() => setSelectedId(null)}
      onEdit={(booking) => setDraft({ booking })}
    />
  )
  const colors = new Map(people.map((item) => [item.id, item.color ?? NO_COLOR]))
  const serviceNames = new Map((services.data ?? []).map((item) => [item.id, item.name]))
  const events: CalendarEvent[] = visitEvents(
    visits,
    prefs.filter,
    prefs.view === 'week' ? person : undefined,
  ).map((event) => ({
    ...event,
    serviceName: serviceNames.get(event.item.service) ?? '',
    color: colors.get(event.resourceId) ?? NO_COLOR,
  }))
  const columns: PersonColumn[] = dayColumns(
    people,
    schedule.data,
    visits,
    start,
    prefs.showEveryone,
  ).map((item) => {
    const day = personDay(schedule.data, item.id, start)
    const absence = day.kind ? t(`staff.timeOff.kinds.${day.kind}`) : t('calendar.absent')
    return {
      id: item.id,
      name: staffName(item),
      color: item.color ?? NO_COLOR,
      hours: day.absent ? absence : day.hours.join(', ') || t('calendar.notWorking'),
      absent: day.absent,
      visits: visitCount(visits, item.id),
    }
  })
  const [min, max] = gridBounds(schedule.data, date)
  const failed = schedule.isError || bookings.isError || staff.isError
  const loading = schedule.isPending || bookings.isPending || staff.isPending

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={1} size="h2">
          {t('modules.calendar')}
        </Title>
        {bookable && !phone && (
          <Button
            leftSection={<IconPlus size={16} />}
            onClick={() =>
              setDraft({ staffMember: prefs.view === 'week' ? person : undefined, day: date })
            }
          >
            {t('calendar.newVisit')}
          </Button>
        )}
      </Group>
      <CalendarTabs active="day" />
      {phone ? (
        <PhoneDay
          date={date}
          onDate={setDate}
          people={people}
          person={person}
          onPerson={(id) => updatePrefs({ person: id })}
          schedule={schedule.data}
          bookings={visits}
          serviceName={(id) => serviceNames.get(id) ?? ''}
          onOpen={(booking) => setSelectedId(booking.id)}
          onBook={
            bookablePeople(people, me).some((item) => item.id === person) ? setDraft : undefined
          }
        />
      ) : (
        <>
          <CalendarToolbar
            date={date}
            onDate={setDate}
            prefs={prefs}
            onPrefs={updatePrefs}
            people={people}
            person={person}
          />
          <Group align="flex-start" wrap="nowrap">
            <Paper withBorder className={classes.calendar} style={{ flex: 1, minWidth: 0 }}>
              {failed ? (
                <Alert color="red" m="md">
                  <Group justify="space-between">
                    {t('calendar.loadFailed')}
                    <Button
                      variant="white"
                      color="red"
                      size="xs"
                      onClick={() => {
                        void schedule.refetch()
                        void bookings.refetch()
                        void staff.refetch()
                      }}
                    >
                      {t('common.retry')}
                    </Button>
                  </Group>
                </Alert>
              ) : loading ? (
                <Center h="100%">
                  <Loader />
                </Center>
              ) : prefs.view === 'day' && columns.length === 0 ? (
                <Center h="100%">
                  <Stack gap={4} align="center">
                    <Text fw={500}>{t('calendar.nobodyWorks')}</Text>
                    <Text size="sm" c="dimmed">
                      {t('calendar.nobodyWorksHint')}
                    </Text>
                  </Stack>
                </Center>
              ) : (
                <Calendar<CalendarEvent, PersonColumn>
                  localizer={localizer}
                  culture="pl"
                  date={date}
                  onNavigate={setDate}
                  view={prefs.view}
                  onView={(view) => updatePrefs({ view: view === 'week' ? 'week' : 'day' })}
                  views={['day', 'week']}
                  toolbar={false}
                  events={events}
                  resources={prefs.view === 'day' ? columns : undefined}
                  selectable={bookable}
                  onSelectSlot={(slot) =>
                    setDraft({
                      start: slot.start,
                      staffMember:
                        typeof slot.resourceId === 'number'
                          ? slot.resourceId
                          : prefs.view === 'week'
                            ? person
                            : undefined,
                    })
                  }
                  resourceIdAccessor="id"
                  resourceTitleAccessor="name"
                  titleAccessor={(event) => clientName(event.booking.client_info)}
                  min={min}
                  max={max}
                  step={15}
                  timeslots={4}
                  scrollToTime={min}
                  slotPropGetter={(slot, resourceId) =>
                    isOffTime(
                      schedule.data,
                      prefs.view === 'day' ? Number(resourceId) : person,
                      slot,
                    )
                      ? { className: classes.off }
                      : {}
                  }
                  onSelectEvent={(event) => setSelectedId(event.booking.id)}
                  eventPropGetter={(event) => ({
                    style: {
                      ...tileStyle(event),
                      outline:
                        event.booking.id === selectedId
                          ? '2px solid var(--mantine-color-dark-6)'
                          : undefined,
                    },
                  })}
                  components={{ event: VisitTile, resourceHeader: PersonHeader }}
                  formats={{ timeGutterFormat: 'H:mm', dayFormat: 'dd D' }}
                />
              )}
            </Paper>
            <Stack w={300} visibleFrom="lg" style={{ flex: 'none' }}>
              {wide && panel ? (
                <Paper withBorder p="sm">
                  {panel}
                </Paper>
              ) : (
                <>
                  <Paper withBorder p="sm">
                    <DatePicker
                      key={dayjs(date).format('YYYY-MM')}
                      value={dayjs(date).format('YYYY-MM-DD')}
                      defaultDate={dayjs(date).format('YYYY-MM-DD')}
                      onChange={(value) => value && setDate(dayjs(value).toDate())}
                    />
                  </Paper>
                  <Paper withBorder p="sm">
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
                  </Paper>
                </>
              )}
            </Stack>
          </Group>
        </>
      )}
      <Drawer
        opened={Boolean(panel) && wide === false}
        onClose={() => setSelectedId(null)}
        position={phone ? 'bottom' : 'right'}
        withCloseButton={false}
        size={phone ? '85%' : 'md'}
        styles={{ content: { maxWidth: '100vw' } }}
      >
        {panel}
      </Drawer>
      <VisitModal
        opened={draft !== null}
        draft={draft ?? {}}
        onClose={() => setDraft(null)}
        onSaved={(booking) => setDate(new Date(booking.items[0].starts_at))}
      />
    </Stack>
  )
}

function PersonHeader({ resource }: ResourceHeaderProps<PersonColumn>) {
  const { t } = useTranslation()
  return (
    <Group gap={6} wrap="nowrap" justify="center" py={4}>
      <ColorSwatch color={resource.color} size={12} withShadow={false} style={{ flex: 'none' }} />
      <Box ta="left" miw={0}>
        <Text size="sm" fw={600} truncate>
          {resource.name}
        </Text>
        <Text size="xs" c={resource.absent ? 'red.8' : 'dimmed'} truncate>
          {resource.hours} · {t('calendar.visitCount', { count: resource.visits })}
        </Text>
      </Box>
    </Group>
  )
}

function linkedDate(value: string | null): Date {
  const day = value ? dayjs(value) : null
  return day?.isValid() ? day.toDate() : new Date()
}
