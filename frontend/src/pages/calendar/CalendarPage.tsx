import 'react-big-calendar/lib/css/react-big-calendar.css'
import 'react-big-calendar/lib/addons/dragAndDrop/styles.css'

import {
  Box,
  Button,
  Center,
  ColorSwatch,
  Group,
  Loader,
  Paper,
  Stack,
  Text,
  UnstyledButton,
  Drawer,
  Menu,
} from '@mantine/core'
import { IconLock, IconPencil, IconPlus } from '@tabler/icons-react'
import { DatePicker } from '@mantine/dates'
import { useInterval, useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { keepPreviousData } from '@tanstack/react-query'
import dayjs from 'dayjs'
import {
  createContext,
  type MouseEvent as ReactMouseEvent,
  type PointerEvent,
  useContext,
  useMemo,
  useRef,
  useState,
} from 'react'
import { Calendar, type EventProps, type ResourceHeaderProps } from 'react-big-calendar'
import dragAndDrop from 'react-big-calendar/lib/addons/dragAndDrop'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'

import { useBookingsCalendarList } from '../../api/generated/bookings/bookings'
import { useSchedulingCalendarRetrieve } from '../../api/generated/scheduling/scheduling'
import { useStaffMembersList } from '../../api/generated/staff/staff'
import { seesEveryone, seesVisitDetails } from '../../auth/access'
import { useCurrentUser } from '../../auth/useMe'
import { formatShortDay } from '../../lib/format'

import { clientName } from '../clients/clients'
import { withAddOnNames } from './addOns'
import {
  type CalendarEvent,
  type CalendarPrefs,
  closedDayName,
  dayColumns,
  fromCalendarTime,
  calendarLocalizer,
  gridBounds,
  isAbsent,
  isOffTime,
  loadPrefs,
  loadState,
  personDay,
  savePrefs,
  slotStart,
  startPerson,
  staffName,
  toCalendarTime,
  plainVisit,
  tileIcons,
  tileStyle,
  viewRange,
  visitCount,
  visitEvents,
  visitStart,
} from './calendar'
import classes from './CalendarPage.module.css'
import { canEdit } from '../staff/schedule/schedule'
import { CalendarHeader } from './CalendarHeader'
import { type CalendarItem, dayLayout } from './dayLayout'
import { ShiftDayModal, type ShiftTarget } from './ShiftDayModal'
import { CalendarLegend, CalendarToolbar } from './CalendarToolbar'
import { useFillHeight } from './useFillHeight'
import { type VisitDraft, VisitModal } from './VisitModal'
import { PhoneDay } from './PhoneDay'
import { useCalendarSync } from './sync'
import { VisitPanel } from './VisitPanel'
import { LoadFailed } from './LoadFailed'
import { MonthView } from './MonthView'
import { VisitTile } from './VisitTile'
import { bookablePeople, canBook } from './visitForm'
import { canDrag, keepHour, mayDropOn, previewClash } from './move'
import { type BlockDraft, BlockModal } from './BlockModal'
import {
  blockEvents,
  type BlockEvent,
  blockPeople,
  blockStyle,
  isBlockEvent,
  mayChangeBlock,
} from './blocks'
import { BlockTile } from './BlockTile'
import { useBlockMove } from './useBlockMove'
import { useVisitMove } from './useVisitMove'
import { useFreedTimes } from './waitlist/useFreedTimes'

const NO_COLOR = '#E9ECEF'
// The addon is CommonJS: depending on the bundler its default export arrives wrapped once more.
const withDragAndDrop =
  (dragAndDrop as unknown as { default?: typeof dragAndDrop }).default ?? dragAndDrop
/** A visit's tile or a block's tile. */
const DnDCalendar = withDragAndDrop<CalendarItem, PersonColumn>(Calendar)

function CalendarTile(props: EventProps<CalendarItem>) {
  const { event } = props
  return isBlockEvent(event) ? (
    <BlockTile {...(props as EventProps<BlockEvent>)} />
  ) : (
    <VisitTile {...(props as EventProps<CalendarEvent>)} />
  )
}

function dayColumnElements(): Element[] {
  return [...document.querySelectorAll('.rbc-time-content > .rbc-day-slot')]
}

/** A column of the day view, with what its header shows. */
/** Opens a column's shift editor (FIX-6); a context keeps the header component stable. */
const ShiftEdit = createContext<{ can: (id: number) => boolean; open: (id: number) => void }>({
  can: () => false,
  open: () => undefined,
})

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
  // The address keeps the day and the open visit (/calendar?date=2026-12-12&visit=42), so Back,
  // a refresh and a link show the same. Without a day it is today.
  const [params, setParams] = useSearchParams()
  const linkedDay = params.get('date')
  const date = useMemo(() => linkedDate(linkedDay), [linkedDay])
  const selectedId = Number(params.get('visit')) || null
  const show = (next: { date?: Date; visit?: number | null }) =>
    setParams(
      (current) => {
        const changed = new URLSearchParams(current)
        if (next.date) {
          const day = dayjs(next.date).format('YYYY-MM-DD')
          if (day === dayjs(toCalendarTime(new Date())).format('YYYY-MM-DD')) changed.delete('date')
          else changed.set('date', day)
        }
        if (next.visit) changed.set('visit', String(next.visit))
        else if (next.visit === null) changed.delete('visit')
        return changed
      },
      { replace: true },
    )
  const goTo = (day: Date) => show({ date: day, visit: null })
  const [savedPrefs, setPrefs] = useState(() => loadPrefs(me.id))
  // The month has no room for a visit, so a link to one shows its day.
  const prefs: CalendarPrefs =
    selectedId !== null && savedPrefs.view === 'month' ? { ...savedPrefs, view: 'day' } : savedPrefs
  const [draft, setDraft] = useState<VisitDraft | null>(null)
  const [shiftTarget, setShiftTarget] = useState<ShiftTarget | null>(null)
  // Hovering one tile of a visit with several services highlights its other tiles.
  const [hoveredId, setHoveredId] = useState<number | null>(null)
  // The tile being dragged and the column under the pointer, for the drag preview.
  const [dragging, setDragging] = useState<number | null>(null)
  const dragTarget = useRef<number | null>(null)
  const freed = useFreedTimes((booking) => {
    show({ date: toCalendarTime(visitStart(booking) ?? new Date()), visit: booking.id })
  })
  const { begin: beginMove, dialog: moveDialog } = useVisitMove(freed)
  const moveBlock = useBlockMove()
  const blocking = blockPeople(me) !== 'none'
  const [blockDraft, setBlockDraft] = useState<BlockDraft | null>(null)
  // A click on the grid of someone who can add blocks asks: a visit or a block.
  const [slotMenu, setSlotMenu] = useState<{
    x: number
    y: number
    start: Date
    person?: number
  } | null>(null)
  const movable = (event: CalendarItem) =>
    isBlockEvent(event)
      ? !event.block.all_day && mayChangeBlock(event.block, me)
      : canDrag(event.booking, me)
  const { ref: gridRef, height: gridHeight } = useFillHeight()
  const wide = useMediaQuery('(min-width: 75em)')
  const bookable = canBook(me)
  // The person picked since the page opened; until then whose day it starts on.
  const [chosen, setChosen] = useState<number | null>(null)
  const updatePrefs = (changes: Partial<CalendarPrefs>) => {
    if (changes.person != null) setChosen(changes.person)
    if (changes.view === 'month' && selectedId !== null) show({ visit: null })
    setPrefs((current) => {
      const next = { ...current, ...changes }
      savePrefs(me.id, next)
      return next
    })
  }
  // Below the tablet breakpoint the calendar is one person's day as a list (CAL-5).
  const phone = useMediaQuery('(max-width: 48em)') ?? false
  // A tablet in portrait: one row of tools, the rarer ones in a menu (UXR-2).
  const tablet = (useMediaQuery('(max-width: 64em)') ?? false) && !phone
  const view = phone ? 'day' : prefs.view
  const [start, end] = viewRange(date, view)
  // The month view reads its own summary (CAL-12), not every visit of six weeks.
  // The grid keeps the previous days while the next ones load; the phone shows a placeholder.
  const inline = { meta: { errorHandledInline: true } }
  const keep = {
    query: {
      ...inline,
      placeholderData: phone ? undefined : keepPreviousData,
      enabled: view !== 'month',
    },
  }
  const schedule = useSchedulingCalendarRetrieve({ start, end }, keep)
  const bookings = useBookingsCalendarList({ start, end }, keep)
  const staff = useStaffMembersList({ query: inline })

  // Without the right to everyone's visits the calendar is one person's own (UXR-4).
  const everyone = seesEveryone(me)
  const details = seesVisitDetails(me)
  const people = (staff.data ?? [])
    .filter((item) => item.is_active !== false && item.takes_bookings !== false)
    .filter((item) => everyone || item.id === me.staff_member)
    .sort((first, second) => first.position - second.position)
  const ids = people.map((item) => item.id)
  const works = (id: number) => personDay(schedule.data, id, start).hours.length > 0
  const person =
    chosen !== null && ids.includes(chosen) ? chosen : startPerson(ids, me, prefs.person, works)
  const visits = details ? (bookings.data ?? []) : (bookings.data ?? []).map(plainVisit)
  useCalendarSync(bookings.data)
  const selected = visits.find((booking) => booking.id === selectedId)
  const panel = selected && (
    <VisitPanel
      booking={selected}
      onClose={() => show({ visit: null })}
      onEdit={(booking) => setDraft({ booking })}
      onMove={(booking) => setDraft({ booking, moving: true })}
      onAgain={(booking, day) => setDraft({ again: booking, day: dayjs(day).toDate() })}
      freed={freed.of(selected)}
      onBook={setDraft}
    />
  )
  // A visit that ends while the calendar is open becomes "not checked out" within a minute.
  const [now, setNow] = useState(() => new Date())
  useInterval(() => setNow(new Date()), 60_000, { autoInvoke: true })
  const colors = new Map(people.map((item) => [item.id, item.color ?? NO_COLOR]))
  const events: CalendarEvent[] = visitEvents(
    visits,
    details ? prefs.filter : 'all',
    prefs.view === 'week' ? person : undefined,
  ).map((event) => ({
    ...event,
    serviceName: withAddOnNames(event.item),
    color: colors.get(event.resourceId) ?? NO_COLOR,
    onHover: setHoveredId,
    opened: event.booking.id === selectedId,
    icons: tileIcons(event.booking, now, { short: event.short, details }),
  }))
  const columns: PersonColumn[] = dayColumns(people, everyone ? prefs.hidden : []).map((item) => {
    const day = personDay(schedule.data, item.id, start)
    const absence = day.kind ? t(`staff.timeOff.kinds.${day.kind}`) : t('calendar.absent')
    return {
      id: item.id,
      name: staffName(item),
      color: item.color ?? NO_COLOR,
      hours: day.absent
        ? absence
        : day.hours.join(', ') || closedDayName(schedule.data, start) || t('calendar.notWorking'),
      absent: day.absent,
      visits: visitCount(visits, item.id),
    }
  })
  /** The week view names the person's time off under the day (FIX-1). */
  const absenceLabel = (day: Date) => {
    if (person === undefined) return null
    const entry = personDay(schedule.data, person, dayjs(day).format('YYYY-MM-DD'))
    if (!entry.absent) return null
    return entry.kind ? t(`staff.timeOff.kinds.${entry.kind}`) : t('calendar.absent')
  }
  const shownPeople =
    prefs.view === 'day' ? columns.map((item) => item.id) : person !== undefined ? [person] : []
  const timedBlocks = blockEvents(schedule.data, shownPeople).filter(
    (event) => !event.block.all_day,
  )
  const [min, max] = gridBounds(schedule.data, date, [...events, ...timedBlocks])
  const blocks = blockEvents(schedule.data, shownPeople, { min, max })
  const items: CalendarItem[] = [...blocks, ...events]

  /** The person of the column under the pointer while a tile is dragged. */
  const track = (pointer: MouseEvent) => {
    const slot = document
      .elementsFromPoint(pointer.clientX, pointer.clientY)
      .find((element) => element.classList.contains('rbc-day-slot'))
    const index = slot ? dayColumnElements().indexOf(slot) : -1
    dragTarget.current = prefs.view === 'day' ? (columns[index]?.id ?? null) : (person ?? null)
  }
  const stopTracking = () => {
    document.removeEventListener('mousemove', track)
    dragTarget.current = null
    setDragging(null)
  }
  const drop = (
    event: CalendarItem,
    start: Date | string,
    end: Date | string,
    resourceId: unknown,
    resize: boolean,
  ) => {
    stopTracking()
    const target = typeof resourceId === 'number' ? resourceId : event.resourceId
    if (isBlockEvent(event)) {
      if (target !== event.resourceId) {
        notifications.show({ message: t('blocks.moveInTimeOnly') })
        return
      }
      void moveBlock(event, fromCalendarTime(new Date(start)), fromCalendarTime(new Date(end)))
      return
    }
    if (!mayDropOn(me, target)) {
      notifications.show({ color: 'red', message: t('move.ownColumnOnly') })
      return
    }
    const move = keepHour({
      booking: event.booking,
      item: event.item,
      start: fromCalendarTime(new Date(start)),
      end: fromCalendarTime(new Date(end)),
      person: target,
      resize,
    })
    const same =
      move.start.getTime() === new Date(event.item.starts_at).getTime() &&
      move.end.getTime() === new Date(event.item.ends_at).getTime() &&
      target === event.resourceId
    if (!same) void beginMove(move)
  }
  // react-big-calendar takes a tap for the start of a long press and drops it, so the page reads
  // the free slot itself. The browser sends no click after scrolling.
  const press = useRef<{ column: Element; x: number; y: number } | null>(null)
  const pressSlot = (event: PointerEvent) => {
    const target = event.target as Element
    const column = target.closest('.rbc-day-slot')
    press.current =
      column && !target.closest('.rbc-event')
        ? { column, x: event.clientX, y: event.clientY }
        : null
  }
  const openSlot = (event: ReactMouseEvent) => {
    const from = press.current
    press.current = null
    if (!from?.column.contains(event.target as Node)) return
    const index = dayColumnElements().indexOf(from.column)
    const box = from.column.getBoundingClientRect()
    const day = prefs.view === 'week' ? dayjs(start).add(index, 'day').toDate() : date
    const target = prefs.view === 'day' ? columns[index]?.id : person
    const begin = fromCalendarTime(slotStart(day, [min, max], (from.y - box.top) / box.height))
    if (blocking) setSlotMenu({ x: from.x, y: from.y, start: begin, person: target })
    else if (bookable) setDraft({ start: begin, staffMember: target })
  }
  const addBlock = () =>
    setBlockDraft({
      day: dayjs(date).format('YYYY-MM-DD'),
      person: prefs.view === 'week' ? person : undefined,
    })
  const queries = [schedule, bookings, staff]
  const state = loadState(queries)
  const retry = () => {
    for (const query of queries) if (query.isError || query.isPending) void query.refetch()
  }

  return (
    // Tabs, actions and the toolbar in two compact rows, so the grid starts high (FIX-5).
    <Stack gap="xs">
      <CalendarHeader active="day">
        {details && !phone && !tablet && view !== 'month' && <CalendarLegend bookable={bookable} />}
        {blocking && !phone && !tablet && (
          <Button variant="default" leftSection={<IconLock size={16} />} onClick={addBlock}>
            {t('blocks.add')}
          </Button>
        )}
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
      </CalendarHeader>
      {phone ? (
        <PhoneDay
          date={date}
          onDate={goTo}
          people={people}
          person={person}
          onPerson={(id) => updatePrefs({ person: id })}
          schedule={schedule.data}
          bookings={visits}
          blocks={blockEvents(schedule.data, person !== undefined ? [person] : []).map(
            (event) => event.block,
          )}
          details={details}
          state={state}
          onRetry={retry}
          onOpen={(booking) => show({ visit: booking.id })}
          onBook={
            bookablePeople(people, me).some((item) => item.id === person) ? setDraft : undefined
          }
        />
      ) : (
        <>
          <CalendarToolbar
            date={date}
            onDate={goTo}
            prefs={prefs}
            onPrefs={updatePrefs}
            people={people}
            person={person}
            everyone={everyone}
            tablet={tablet}
            details={details}
            bookable={bookable}
            onBlock={blocking ? addBlock : undefined}
          />
          {view === 'month' ? (
            <MonthView
              date={date}
              people={people}
              person={
                everyone && prefs.monthPerson !== null && ids.includes(prefs.monthPerson)
                  ? prefs.monthPerson
                  : null
              }
              onOpenDay={(day) => {
                goTo(dayjs(day).toDate())
                updatePrefs({ view: 'day' })
              }}
            />
          ) : (
            <>
              <Group ref={gridRef} h={gridHeight} align="stretch" wrap="nowrap" gap="sm">
                <Paper
                  withBorder
                  className={`${classes.calendar} ${prefs.view === 'week' ? classes.week : ''}`}
                  style={{ flex: 1, minWidth: 0 }}
                  onPointerDown={pressSlot}
                  onClick={openSlot}
                >
                  {state === 'failed' ? (
                    <Box p="md">
                      <LoadFailed onRetry={retry} />
                    </Box>
                  ) : state === 'loading' ? (
                    <Center h="100%">
                      <Loader />
                    </Center>
                  ) : prefs.view === 'day' && columns.length === 0 ? (
                    <Center h="100%">
                      <Stack gap={4} align="center">
                        <Text fw={500}>
                          {t(everyone ? 'calendar.nobodyShown' : 'calendar.noOwnColumn')}
                        </Text>
                        <Text size="sm" c="dimmed">
                          {t(everyone ? 'calendar.nobodyShownHint' : 'calendar.noOwnColumnHint')}
                        </Text>
                      </Stack>
                    </Center>
                  ) : (
                    <ShiftEdit.Provider
                      value={{
                        can: (id) => people.some((item) => item.id === id && canEdit(me, item)),
                        open: (id) => {
                          const target = people.find((item) => item.id === id)
                          if (target)
                            setShiftTarget({
                              person: target,
                              day: dayjs(date).format('YYYY-MM-DD'),
                            })
                        },
                      }}
                    >
                      <DnDCalendar
                        draggableAccessor={movable}
                        resizableAccessor={movable}
                        onDragStart={({ event }) => {
                          if (isBlockEvent(event)) return
                          setDragging(event.id)
                          document.addEventListener('mousemove', track)
                          document.addEventListener('mouseup', stopTracking, { once: true })
                        }}
                        onEventDrop={({ event, start, end, resourceId }) =>
                          drop(event, start, end, resourceId, false)
                        }
                        onEventResize={({ event, start, end }) =>
                          drop(event, start, end, event.resourceId, true)
                        }
                        localizer={calendarLocalizer}
                        culture="pl"
                        date={date}
                        onNavigate={goTo}
                        view={prefs.view}
                        onView={(view) => updatePrefs({ view: view === 'week' ? 'week' : 'day' })}
                        views={['day', 'week']}
                        toolbar={false}
                        events={items}
                        resources={prefs.view === 'day' ? columns : undefined}
                        resourceIdAccessor="id"
                        resourceTitleAccessor="name"
                        titleAccessor={(event) =>
                          isBlockEvent(event) ? event.title : clientName(event.booking.client_info)
                        }
                        min={min}
                        max={max}
                        step={5}
                        timeslots={12}
                        scrollToTime={min}
                        slotPropGetter={(slot, resourceId) => {
                          const who = prefs.view === 'day' ? Number(resourceId) : person
                          // Time off has its own marking, so it does not look like a free day.
                          if (isAbsent(schedule.data, who, slot))
                            return { className: classes.absent }
                          return isOffTime(schedule.data, who, slot)
                            ? { className: classes.off }
                            : {}
                        }}
                        onSelectEvent={(event) => {
                          if (!isBlockEvent(event)) show({ visit: event.booking.id })
                          else if (mayChangeBlock(event.block, me)) {
                            setBlockDraft({ occurrence: event.block })
                          }
                        }}
                        eventPropGetter={(event, start, end) => {
                          if (isBlockEvent(event)) {
                            return {
                              className: mayChangeBlock(event.block, me)
                                ? classes.movable
                                : undefined,
                              style: blockStyle(event),
                            }
                          }
                          // The drag preview: red where the person is busy or not allowed.
                          const target = dragTarget.current ?? event.resourceId
                          const moved =
                            event.id === dragging &&
                            (start.getTime() !== toCalendarTime(event.item.starts_at).getTime() ||
                              end.getTime() !== toCalendarTime(event.item.ends_at).getTime() ||
                              target !== event.resourceId)
                          const shown = keepHour({
                            booking: event.booking,
                            item: event.item,
                            start: fromCalendarTime(start),
                            end: fromCalendarTime(end),
                            person: target,
                            resize: false,
                          })
                          const refused =
                            moved &&
                            (!mayDropOn(me, target) ||
                              previewClash(
                                events,
                                event.booking.id,
                                target,
                                shown.start,
                                shown.end,
                              ))
                          return {
                            className: [
                              canDrag(event.booking, me) ? classes.movable : '',
                              refused ? classes.refused : '',
                            ].join(' '),
                            style: {
                              ...tileStyle(event),
                              outline:
                                event.booking.id === selectedId
                                  ? '2px solid var(--mantine-color-dark-6)'
                                  : undefined,
                              boxShadow:
                                event.booking.id === hoveredId && event.booking.items.length > 1
                                  ? '0 0 0 2px var(--mantine-color-brand-5)'
                                  : undefined,
                            },
                          }
                        }}
                        components={{
                          event: CalendarTile,
                          resourceHeader: PersonHeader,
                          week: {
                            header: ({ date: day }) => (
                              <WeekDayHeader
                                day={day}
                                absence={absenceLabel(day)}
                                closed={closedDayName(
                                  schedule.data,
                                  dayjs(day).format('YYYY-MM-DD'),
                                )}
                              />
                            ),
                          },
                        }}
                        formats={{ timeGutterFormat: 'H:mm', dayFormat: 'dd D' }}
                        dayLayoutAlgorithm={dayLayout}
                        getNow={() => toCalendarTime(new Date())}
                      />
                    </ShiftEdit.Provider>
                  )}
                </Paper>
                {(prefs.sidePanel || (wide && panel)) && (
                  // A long visit scrolls here, not the whole page.
                  <Stack w={300} visibleFrom="lg" style={{ flex: 'none', overflowY: 'auto' }}>
                    {wide && panel ? (
                      <Paper withBorder p="sm">
                        {panel}
                      </Paper>
                    ) : (
                      <Paper withBorder p="sm">
                        <DatePicker
                          key={dayjs(date).format('YYYY-MM')}
                          value={dayjs(date).format('YYYY-MM-DD')}
                          defaultDate={dayjs(date).format('YYYY-MM-DD')}
                          onChange={(value) => value && goTo(dayjs(value).toDate())}
                        />
                      </Paper>
                    )}
                  </Stack>
                )}
              </Group>
            </>
          )}
        </>
      )}
      <Drawer
        opened={Boolean(panel) && wide === false}
        onClose={() => show({ visit: null })}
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
        onSaved={(booking) => {
          show({ date: toCalendarTime(visitStart(booking) ?? new Date()) })
          if (draft?.booking) void freed.notify(draft.booking, booking)
        }}
      />
      {moveDialog}
      <BlockModal draft={blockDraft} people={people} onClose={() => setBlockDraft(null)} />
      <ShiftDayModal target={shiftTarget} onClose={() => setShiftTarget(null)} />
      <Menu
        opened={slotMenu !== null}
        onChange={(opened) => !opened && setSlotMenu(null)}
        position="bottom-start"
        withinPortal
      >
        <Menu.Target>
          <div
            style={{
              position: 'fixed',
              left: slotMenu?.x ?? 0,
              top: slotMenu?.y ?? 0,
              width: 1,
              height: 1,
            }}
          />
        </Menu.Target>
        <Menu.Dropdown>
          {bookable && (
            <Menu.Item
              leftSection={<IconPlus size={16} />}
              onClick={() =>
                slotMenu && setDraft({ start: slotMenu.start, staffMember: slotMenu.person })
              }
            >
              {t('calendar.newVisit')}
            </Menu.Item>
          )}
          <Menu.Item
            leftSection={<IconLock size={16} />}
            onClick={() =>
              slotMenu &&
              setBlockDraft({
                day: dayjs(toCalendarTime(slotMenu.start)).format('YYYY-MM-DD'),
                time: dayjs(toCalendarTime(slotMenu.start)).format('HH:mm'),
                person: slotMenu.person,
              })
            }
          >
            {t('blocks.add')}
          </Menu.Item>
        </Menu.Dropdown>
      </Menu>
    </Stack>
  )
}

function PersonHeader({ resource }: ResourceHeaderProps<PersonColumn>) {
  const { t } = useTranslation()
  const shift = useContext(ShiftEdit)
  const content = (
    <Group gap={6} wrap="nowrap" justify="center" py={4} miw={0}>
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
  if (!shift.can(resource.id)) return content
  return (
    <UnstyledButton
      w="100%"
      aria-label={t('calendar.shift.edit', { name: resource.name })}
      title={t('calendar.shift.edit', { name: resource.name })}
      onClick={() => shift.open(resource.id)}
    >
      <Group gap={4} wrap="nowrap" justify="center">
        {content}
        <IconPencil size={14} color="var(--mantine-color-dimmed)" style={{ flex: 'none' }} />
      </Group>
    </UnstyledButton>
  )
}

function WeekDayHeader({
  day,
  absence,
  closed,
}: {
  day: Date
  absence: string | null
  /** The name of a day the salon is closed. */
  closed: string | null
}) {
  return (
    <Box py={2}>
      <Text size="sm" fw={600}>
        {formatShortDay(dayjs(day).format('YYYY-MM-DD'))}
      </Text>
      {(absence ?? closed) && (
        <Text size="xs" c={absence ? 'red.8' : 'dimmed'} truncate title={absence ?? closed ?? ''}>
          {absence ?? closed}
        </Text>
      )}
    </Box>
  )
}

function linkedDate(value: string | null): Date {
  const day = value ? dayjs(value) : null
  return day?.isValid() ? day.toDate() : toCalendarTime(new Date())
}
