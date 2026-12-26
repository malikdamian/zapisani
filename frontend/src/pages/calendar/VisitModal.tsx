import {
  ActionIcon,
  Alert,
  Anchor,
  Badge,
  Button,
  Checkbox,
  Chip,
  ColorSwatch,
  Grid,
  Group,
  Loader,
  Modal,
  NumberInput,
  Paper,
  Select,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useDebouncedValue, useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import {
  IconAlertTriangle,
  IconArrowUp,
  IconPlus,
  IconUserExclamation,
  IconX,
} from '@tabler/icons-react'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { type ReactNode, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError, apiErrorMessages } from '../../api/client'
import {
  useBookingsLastServicesList,
  bookingsCheckCreate,
  useBookingsCalendarList,
  useBookingsCreate,
  useBookingsPartialUpdate,
} from '../../api/generated/bookings/bookings'
import type {
  AddOn,
  Booking,
  CheckRequest,
  LastService,
  Plan,
  Service,
  StaffMember,
  WaitlistEntry,
} from '../../api/generated/model'
import { useSchedulingCalendarRetrieve } from '../../api/generated/scheduling/scheduling'
import {
  useServicesAddOnsList,
  useServicesCategoriesList,
  useServicesList,
} from '../../api/generated/services/services'
import { useStaffMembersList } from '../../api/generated/staff/staff'
import { useStationsUnitsList } from '../../api/generated/stations/stations'
import { useCurrentUser } from '../../auth/useMe'
import {
  APP_TIME_ZONE,
  formatDate,
  formatDateTime,
  formatDuration,
  formatPrice,
} from '../../lib/format'
import { StickyFooter } from '../../components/StickyFooter'
import { UnsavedDialog } from '../../components/UnsavedDialog'
import { useCloseGuard, useReportChanges } from '../../components/useCloseGuard'
import { clientName } from '../clients/clients'
import { PackageHint } from '../packages/PackageHint'
import {
  addOnMinutes,
  keepsLength,
  offeredAddOns,
  toggleAddOn,
  withoutTime,
  withTime,
} from './addOns'
import { isActive, staffName, visitStart } from './calendar'
import { ClientSection } from './ClientSection'
import { EMPTY_CLIENT, type NewClient, useSaveClient, type VisitClient } from './newClient'
import { type FreePick, FreeTimes } from './FreeTimes'
import { placeRows } from './freeStarts'
import { type ServiceOption, serviceFilterWithOthers } from './serviceFilter'
import { TimeSelect } from './TimeSelect'
import { useFreeStarts } from './useFreeStarts'
import {
  addOnsPrice,
  lastChanges,
  lastDay,
  sameAsLast,
  addRow,
  bookablePeople,
  type BusySpan,
  changeRow,
  checkRequest,
  choosePerson,
  freePerson,
  missingFields,
  moveRowUp,
  othersServices,
  removeRow,
  rowEnd,
  rowsOf,
  againRows,
  rowServiceIds,
  serviceGroups,
  type ServiceRow,
  toMinutes,
  visitSummary,
  worksBetween,
} from './visitForm'
import { TellClient } from './TellClient'
import { readsVisits } from './refresh'
import { ShiftDayModal, type ShiftTarget } from './ShiftDayModal'
import { canEdit } from '../staff/schedule/schedule'
import type { WaitlistDraft } from './waitlist/waitlist'
import { WaitlistModal } from './waitlist/WaitlistModal'

/** What the form starts with: an empty slot gives the person and the time, a card the client,
 * and a visit being edited everything. */
export type VisitDraft = {
  staffMember?: number
  start?: Date
  /** Only the day, e.g. from the "Nowa wizyta" button of a day that is not today. */
  day?: Date
  client?: VisitClient
  booking?: Booking
  /** The service, e.g. the one she should come back for (RET-4). */
  service?: number
  /** A client to add, e.g. with the number typed in the quick search. */
  newClient?: Partial<NewClient>
  /** "Przenieś": the visit's form with free starts for the whole visit. */
  moving?: boolean
  /** "Umów ponownie" (CAL-11): a new visit like this one, on ``day``. */
  again?: Booking
  /** The waitlist entry this visit answers (WL-3); saving it takes her off the list. */
  waiting?: WaitlistEntry
}

type Props = {
  opened: boolean
  draft: VisitDraft
  onClose: () => void
  onSaved?: (booking: Booking) => void
}

/** "Nowa wizyta" with one or more services (CAL-3, CAL-8), built from the mockups `NowaWizyta`. */
export function VisitModal({ opened, draft, onClose, onSaved }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  // "Dopisz do oczekujących": the waitlist form takes over what was already chosen here (WL-2).
  const [waitlist, setWaitlist] = useState<WaitlistDraft | null>(null)
  const addOns = useServicesAddOnsList({ query: { enabled: opened } })
  const guard = useCloseGuard(onClose)
  return (
    <>
      <Modal
        opened={opened}
        {...guard.modal}
        title={t(draft.moving ? 'move.title' : draft.booking ? 'visit.editTitle' : 'visit.title')}
        size="xl"
        fullScreen={isPhone}
      >
        {/* Booking again starts from the add-ons still on the list, so it waits for the list. */}
        {opened && draft.again && addOns.isPending && <Loader />}
        {opened && !(draft.again && addOns.isPending) && (
          <VisitForm
            draft={draft}
            addOns={addOns.data ?? []}
            onChanged={guard.onChanged}
            onCancel={onClose}
            onSaved={(booking) => {
              onClose()
              onSaved?.(booking)
            }}
            onWaitlist={(next) => {
              onClose()
              setWaitlist(next)
            }}
          />
        )}
      </Modal>
      <UnsavedDialog {...guard.dialog} />
      <WaitlistModal draft={waitlist} onClose={() => setWaitlist(null)} />
    </>
  )
}

function firstRow(draft: VisitDraft, services: readonly Service[]): ServiceRow {
  const service = services.find((item) => item.id === (draft.waiting?.service ?? draft.service))
  return {
    key: 0,
    service: service?.id ?? null,
    person: draft.staffMember ?? null,
    autoPerson: draft.staffMember === undefined,
    time: draft.start ? dayjs(draft.start).tz(APP_TIME_ZONE).format('HH:mm') : null,
    minutes: draft.waiting?.duration_minutes ?? service?.duration_minutes ?? null,
    resource: null,
    price: service?.price ?? null,
    priceMax: service?.price_max ?? null,
  }
}

/** Minutes of ``day`` in the salon, or null for a moment on another day. */
function minuteOfDay(moment: string, day: string): number | null {
  const local = dayjs(moment).tz(APP_TIME_ZONE)
  return local.format('YYYY-MM-DD') === day ? local.hour() * 60 + local.minute() : null
}

function VisitForm({
  draft,
  addOns,
  onChanged,
  onCancel,
  onSaved,
  onWaitlist,
}: {
  draft: VisitDraft
  addOns: readonly AddOn[]
  onChanged: (changed: boolean) => void
  onCancel: () => void
  onSaved: (booking: Booking) => void
  onWaitlist: (draft: WaitlistDraft) => void
}) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const [shiftTarget, setShiftTarget] = useState<ShiftTarget | null>(null)
  const queryClient = useQueryClient()
  const staff = useStaffMembersList()
  const people = bookablePeople(staff.data ?? [], me)
  const services = useServicesList()
  const editing = draft.booking
  const [client, setClient] = useState<VisitClient | null>(
    editing?.client_info ?? draft.again?.client_info ?? draft.client ?? null,
  )
  const [newClient, setNewClient] = useState<NewClient | null>(
    draft.newClient ? { ...EMPTY_CLIENT, ...draft.newClient } : null,
  )
  const [day, setDay] = useState(() => {
    const start = (editing && visitStart(editing)) ?? draft.start
    return start
      ? dayjs(start).tz(APP_TIME_ZONE).format('YYYY-MM-DD')
      : dayjs(draft.day).format('YYYY-MM-DD')
  })
  const [rows, setRows] = useState<ServiceRow[]>(() =>
    editing
      ? rowsOf(editing)
      : draft.again
        ? againRows(draft.again, services.data ?? [], addOns)
        : [firstRow(draft, services.data ?? [])],
  )
  const nextKey = useRef(rows.length)
  const schedule = useSchedulingCalendarRetrieve({ start: day, end: day })
  const dayVisits = useBookingsCalendarList({ start: day, end: day })
  const works = (id: number) =>
    (schedule.data?.shifts ?? []).some((shift) => shift.staff_member === id && shift.date === day)
  // A person the user may not book for is never kept. Without one the service chooses her (it may
  // be there from the start, from the waitlist), unless the user can book only for herself.
  const bookable = (id: number | null) => id !== null && people.some((item) => item.id === id)
  const withoutPerson = (row: ServiceRow) => {
    if (people.length === 1) return people[0].id
    if (row.service === null || !row.autoPerson) return null
    return choosePerson(row.service, null, people, 0, 0, works, [])
  }
  const resolved = rows.map((row) => ({
    ...row,
    person: bookable(row.person) ? row.person : withoutPerson(row),
  }))
  const [note, setNote] = useState(editing?.note ?? '')
  useReportChanges([client?.id, newClient, day, rows, note], onChanged)
  const [override, setOverride] = useState(false)
  const [errors, setErrors] = useState<string[]>([])
  const lastServices = useBookingsLastServicesList(
    { client: client?.id ?? 0 },
    { query: { enabled: client !== null } },
  )
  const saveClient = useSaveClient()
  const createBooking = useBookingsCreate({ mutation: { meta: { errorHandledInline: true } } })
  const updateBooking = useBookingsPartialUpdate({
    mutation: { meta: { errorHandledInline: true } },
  })

  const choice = checkRequest(day, resolved)
  // A visit being moved must not clash with itself.
  const body: CheckRequest | null = choice && {
    ...choice,
    ...(editing && { booking: editing.id }),
    ...(client && { client: client.id }),
  }
  const [checked] = useDebouncedValue(body ? JSON.stringify(body) : '', 250)
  const check = useQuery({
    queryKey: ['/api/bookings/check/', checked],
    queryFn: ({ signal }) => bookingsCheckCreate(JSON.parse(checked) as CheckRequest, { signal }),
    enabled: checked !== '',
    placeholderData: keepPreviousData,
    meta: { errorHandledInline: true },
  })
  const plan = body && check.data ? check.data : undefined
  const conflicts = plan?.item_conflicts ?? []
  const warnings = plan?.warnings ?? []
  const mayOverride = me.permissions.includes('override_booking_rules')

  const resetCheck = () => setOverride(false)
  const update = (next: ServiceRow[]) => {
    setRows(next)
    resetCheck()
  }
  const newClientReady = newClient !== null && newClient.first_name.trim() && newClient.phone.trim()
  const ready =
    (client !== null || newClientReady) &&
    body !== null &&
    checked === JSON.stringify(body) &&
    check.isSuccess &&
    !check.isFetching &&
    conflicts.length === 0 &&
    (warnings.length === 0 || override)
  // Saving stays possible to click: a click says what is missing (UI review N1).
  const missing = missingFields({
    client: client !== null || Boolean(newClientReady),
    service: resolved.every((row) => row.service !== null),
    person: resolved.every((row) => row.person !== null),
    time: resolved.every((row) => row.time !== null),
    minutes: resolved.every((row) => Boolean(row.minutes)),
  })
  const [triedSaving, setTriedSaving] = useState(false)
  const form = useRef<HTMLDivElement>(null)
  /** After the next render, which may still add or mark the field. */
  const focusField = (selector: string) =>
    requestAnimationFrame(() => {
      const field = form.current?.querySelector<HTMLElement>(selector)
      field?.scrollIntoView({ block: 'center' })
      field?.focus({ preventScroll: true })
    })
  // Opened from the button, not a slot: the free starts of the day for the whole visit.
  const fromButton = (!editing && !draft.start) || Boolean(draft.moving)
  // Booking again keeps the hour; the free starts show only when it is not free (CAL-11).
  // Once the chosen time was taken, the free ones stay while the user picks among them.
  const [taken, setTaken] = useState(false)
  if (conflicts.length > 0 && !taken) setTaken(true)
  const showStarts = taken || (fromButton && (!draft.again || warnings.length > 0))
  const [first] = resolved
  const free = useFreeStarts(resolved, day, people, {
    enabled: showStarts,
    booking: editing?.id,
    taken,
  })
  const summary = visitSummary(resolved)
  const chosenServices = resolved.flatMap((row) => (row.service === null ? [] : [row.service]))
  // The API counts the saved visit already, for the client it was saved with.
  const savedServices =
    editing && editing.client === client?.id ? editing.items.map((item) => item.service) : []

  /** Other visits of the day and the rows above, for choosing a free person. */
  const busyBefore = (index: number): BusySpan[] => {
    const visits = (dayVisits.data ?? [])
      .filter((booking) => booking.id !== editing?.id && isActive(booking.status))
      .flatMap((booking) => booking.items)
      .flatMap((item) => {
        const from = minuteOfDay(item.starts_at, day)
        const to = minuteOfDay(item.ends_at, day)
        return from === null || to === null ? [] : [{ person: item.staff_member, from, to }]
      })
    const above = resolved.slice(0, index).flatMap((row) => {
      const end = rowEnd(row)
      return row.person === null || row.time === null || end === null
        ? []
        : [{ person: row.person, from: toMinutes(row.time), to: end }]
    })
    return [...visits, ...above]
  }

  /** ``switchPerson``: the service is another person's, found in the search. */
  const pickService = (index: number, service: Service | null, switchPerson = false) => {
    const row = resolved[index]
    const minutes = service?.duration_minutes ?? null
    let { person, autoPerson } = row
    if (service && (row.autoPerson || person === null || switchPerson)) {
      const from = row.time === null ? null : toMinutes(row.time)
      const to = (from ?? 0) + (minutes ?? 0)
      person = choosePerson(
        service.id,
        index > 0 ? resolved[index - 1].person : person,
        people,
        from ?? 0,
        to,
        from === null ? works : (id) => worksBetween(schedule.data, id, day, from, to),
        from === null ? [] : busyBefore(index),
      )
      autoPerson = true
    }
    update(
      changeRow(rows, index, {
        service: service?.id ?? null,
        minutes,
        person,
        autoPerson,
        resource: null,
        price: service?.price ?? null,
        priceMax: service?.price_max ?? null,
        ownPrice: false,
        addOns: [],
      }),
    )
  }

  const pickTime = (index: number, time: string | null) => {
    const row = resolved[index]
    if (time === null || row.service === null || !row.minutes || !row.autoPerson) {
      update(changeRow(rows, index, { time }))
      return
    }
    const from = toMinutes(time)
    const to = from + row.minutes
    const person = freePerson(
      row.service,
      row.person,
      people,
      from,
      to,
      (id) => worksBetween(schedule.data, id, day, from, to),
      busyBefore(index),
    )
    const resource = person === row.person ? row.resource : null
    update(changeRow(rows, index, { time, person, resource }))
  }

  const pickFree = ({ day: other, person, start }: FreePick) => {
    if (other) setDay(other)
    // The station is chosen again: the one of the old time may be taken then.
    const moved = resolved.map((row) => ({
      ...row,
      resource: null,
      ...(person === undefined ? {} : { person, autoPerson: false }),
    }))
    update(placeRows(moved, start))
  }

  /** Whether the person is busy even without the time of the add-ons, so "Dodaj bez wydłużania"
   * would not help. */
  const busyAnyway = (index: number): boolean => {
    const row = resolved[index]
    const end = rowEnd(row)
    if (row.time === null || end === null) return false
    const from = toMinutes(row.time)
    const to = end - addOnMinutes(row)
    return busyBefore(index).some(
      (span) => span.person === row.person && span.from < to && from < span.to,
    )
  }

  const toWaitlist = () => {
    const chosen = services.data?.find((item) => item.id === first.service)
    const minutes = first.minutes === null ? null : first.minutes - addOnMinutes(first)
    onWaitlist({
      client,
      newClient,
      service: first.service,
      // The service's own length stays its own when the price list changes.
      minutes: minutes === chosen?.duration_minutes ? null : minutes,
      person: first.service === null ? null : first.person,
    })
  }

  const save = async () => {
    if (!body) return
    setErrors([])
    try {
      let chosen = client
      if (!chosen && newClient) {
        chosen = await saveClient.save(newClient)
        // A failed visit then keeps the client instead of adding her twice.
        setClient(chosen)
        setNewClient(null)
      }
      if (!chosen) return
      const data = { client: chosen.id, note, items: body.items, accept_warnings: override }
      // Another client chosen in the form does not take this one off the list.
      const fromList = draft.waiting?.client === chosen.id ? draft.waiting : undefined
      const booking = editing
        ? await updateBooking.mutateAsync({
            id: editing.id,
            data: { ...data, version: editing.version },
          })
        : await createBooking.mutateAsync({
            data: fromList ? { ...data, waitlist_entry: fromList.id } : data,
          })
      await queryClient.invalidateQueries({ predicate: readsVisits })
      notifications.show({
        color: 'green',
        message: t(fromList ? 'waitlist.booked' : 'visit.saved', {
          client: clientName(chosen),
          when: formatDateTime(visitStart(booking) ?? ''),
        }),
      })
      onSaved(booking)
    } catch (problem) {
      if (problem instanceof ApiError && problem.status === 409) {
        setErrors([t('visitPanel.changedMeanwhile')])
        void queryClient.invalidateQueries({ predicate: readsVisits })
        return
      }
      const messages = apiErrorMessages(problem)
      const found = [messages.message, ...Object.values(messages.fields)].filter(
        (text): text is string => Boolean(text),
      )
      setErrors(found.length ? found : [t('errors.generic')])
      void check.refetch()
      // The slot may have just been taken on another device: show the calendar as it is now.
      void queryClient.invalidateQueries({ predicate: readsVisits })
    }
  }

  const freeTimes = showStarts && (
    <FreeTimes
      day={day}
      chosen={first.time}
      several={resolved.length > 1}
      people={people}
      free={free}
      onPick={pickFree}
      onWaitlist={editing || draft.waiting ? undefined : toWaitlist}
    />
  )

  return (
    <Stack ref={form}>
      <ShiftDayModal target={shiftTarget} onClose={() => setShiftTarget(null)} />
      {draft.again && (
        <Text size="sm" c="dimmed">
          {t('again.from', { date: formatDate(visitStart(draft.again) ?? '') })}
        </Text>
      )}
      <ClientSection
        client={client}
        onClient={(chosen) => {
          setClient(chosen)
          // The search field with the focus is gone: go on with the first service.
          if (chosen && first.service === null) focusField('[data-field="service"]')
        }}
        newClient={newClient}
        onNewClient={setNewClient}
        marked={triedSaving}
      />

      <DatePickerInput
        label={t('visit.day')}
        value={day}
        onChange={(value) => {
          if (value) setDay(dayjs(value).format('YYYY-MM-DD'))
          resetCheck()
        }}
        valueFormat="dd DD.MM.YYYY"
        w={170}
      />
      {fromButton && freeTimes}

      <Stack gap="xs">
        {resolved.map((row, index) => (
          <ServiceRowFields
            key={row.key}
            row={row}
            index={index}
            count={resolved.length}
            people={people}
            services={services.data ?? []}
            addOns={addOns}
            busyAnyway={busyAnyway(index)}
            plan={plan}
            last={
              client ? lastServices.data?.find((item) => item.service === row.service) : undefined
            }
            marked={triedSaving}
            opensAt={schedule.data?.days.find((item) => item.date === day)?.opens_at ?? null}
            karnet={
              client &&
              row.service !== null && (
                <PackageHint
                  client={client.id}
                  day={day}
                  service={row.service}
                  adding={chosenServices}
                  saved={savedServices}
                />
              )
            }
            onService={(service, others) => pickService(index, service, others)}
            onTime={(time) => pickTime(index, time)}
            onChange={(changes) => update(changeRow(rows, index, changes))}
            onMoveUp={() => update(moveRowUp(rows, index))}
            onRemove={() => update(removeRow(rows, index))}
            onEditShift={(person) =>
              canEdit(me, person) ? () => setShiftTarget({ person, day }) : undefined
            }
          />
        ))}
        {/* Under the hour that turned out to be taken. */}
        {!fromButton && freeTimes}
        <Group gap="xs">
          <Button
            variant="subtle"
            leftSection={<IconPlus size={16} />}
            onClick={() => {
              update(addRow(resolved, nextKey.current))
              nextKey.current += 1
            }}
          >
            {t('visit.addService')}
          </Button>
          <Text size="xs" c="dimmed">
            {t('visit.addServiceHint')}
          </Text>
        </Group>
      </Stack>

      <TextInput
        aria-label={t('visit.note')}
        placeholder={t('visit.note')}
        value={note}
        onChange={(event) => setNote(event.currentTarget.value)}
      />

      {plan?.needs_guardian && (
        <Alert color="orange" variant="light" icon={<IconUserExclamation size={16} />}>
          <Text size="sm">{t('visitForms.bookingGuardian')}</Text>
        </Alert>
      )}
      {plan && <TellClient advice={plan.advice} />}
      {body && check.isFetching && !plan && <Loader size="sm" />}
      {conflicts.length === 0 && warnings.length > 0 && mayOverride && (
        <Checkbox
          label={t('visit.override')}
          checked={override}
          onChange={(event) => setOverride(event.currentTarget.checked)}
        />
      )}
      {errors.map((message) => (
        <Alert key={message} color="red">
          <Text size="sm">
            <strong>{t('visit.cannotSave')}</strong> {message}
          </Text>
        </Alert>
      ))}

      <StickyFooter justify="space-between">
        {triedSaving && missing.length > 0 && (
          <Text size="sm" c="red" w="100%" role="alert">
            {t('visit.missing', {
              fields: missing.map((field) => t(`visit.missingFields.${field}`)).join(', '),
            })}
          </Text>
        )}
        <Text fw={600}>
          {summary
            ? t('visit.summary', {
                from: summary.from,
                to: summary.to,
                services: t('visit.servicesCount', { count: summary.count }),
                price: formatPrice(summary.price, summary.priceMax),
              })
            : ''}
        </Text>
        <Group w={{ base: '100%', sm: 'auto' }} justify="space-between" gap="sm">
          {!editing && !draft.waiting && (
            <Button variant="subtle" onClick={toWaitlist}>
              {t('waitlist.fromVisit')}
            </Button>
          )}
          <Button variant="default" onClick={onCancel}>
            {t('common.cancel')}
          </Button>
          <Button
            onClick={() => {
              if (missing.length > 0) {
                setTriedSaving(true)
                focusField('[aria-invalid="true"]')
              } else void save()
            }}
            disabled={missing.length === 0 && !ready}
            loading={saveClient.isPending || createBooking.isPending || updateBooking.isPending}
            w={{ base: '100%', sm: 'auto' }}
          >
            {t(editing ? 'visit.saveChanges' : 'visit.save')}
          </Button>
        </Group>
      </StickyFooter>
    </Stack>
  )
}

const SHIFT_WARNINGS: readonly string[] = ['no_shift', 'outside_shift']

function ServiceRowFields({
  row,
  index,
  count,
  people,
  services,
  addOns,
  busyAnyway,
  plan,
  last,
  marked,
  opensAt,
  karnet,
  onService,
  onTime,
  onChange,
  onMoveUp,
  onRemove,
  onEditShift,
}: {
  row: ServiceRow
  index: number
  count: number
  people: readonly StaffMember[]
  services: readonly Service[]
  addOns: readonly AddOn[]
  /** Without its add-ons the service would still not fit. */
  busyAnyway: boolean
  plan: Plan | undefined
  /** What the client had the last time she had this service (UX-4). */
  last: LastService | undefined
  /** Marks what is still missing, after a try to save. */
  marked: boolean
  /** When the salon opens that day. */
  opensAt: string | null
  /** What the client's karnety have left for the service. */
  karnet: ReactNode
  /** ``others``: the row's person does not do the service. */
  onService: (service: Service | null, others: boolean) => void
  onTime: (time: string | null) => void
  onChange: (changes: Partial<ServiceRow>) => void
  onMoveUp: () => void
  onRemove: () => void
  /** "Zmień grafik" under a shift warning, for whoever may edit the person's schedule (FIX-6). */
  onEditShift: (person: StaffMember) => (() => void) | undefined
}) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)') ?? false
  const categories = useServicesCategoriesList()
  const units = useStationsUnitsList()
  const [choosingStation, setChoosingStation] = useState(false)
  const [allServices, setAllServices] = useState(false)
  const service = services.find((item) => item.id === row.service) ?? null
  const person = people.find((item) => item.id === row.person)
  const only = rowServiceIds(person, row.service, allServices)
  const others = othersServices(services, people, only)
  const othersHeading = t('visit.othersServices')
  const groups = [
    ...serviceGroups(categories.data ?? [], services, '', only).map((group) => ({
      group: group.category.name,
      items: group.services.map((item) => ({ value: String(item.id), label: item.name })),
    })),
    {
      group: othersHeading,
      items: others.map((item): ServiceOption => ({
        value: String(item.id),
        label: item.name,
        category: categories.data?.find((category) => category.id === item.category)?.name,
      })),
    },
  ]
  const planned = plan?.items.find((item) => item.item === index)
  const conflicts = (plan?.item_conflicts ?? []).filter((item) => item.item === index)
  const warnings = (plan?.warnings ?? []).filter((item) => item.item === index)
  const typeUnits = (units.data ?? []).filter(
    (unit) => unit.resource_type === service?.resource_type && !unit.is_archived,
  )
  const station = typeUnits.find((unit) => unit.id === (row.resource ?? planned?.resource))
  const own = person?.stations ?? []
  // Labels above the first row only, as a table header; on a phone every row has them.
  const label = (text: string) => (index === 0 || isPhone ? text : undefined)
  const end = rowEnd(row)
  const offered = offeredAddOns(row, addOns)
  const extras = addOnsPrice(row)

  return (
    <Paper withBorder p="xs">
      <Group align="flex-start" wrap="nowrap" gap="xs">
        <Badge circle variant="light" mt={index === 0 || isPhone ? 30 : 8}>
          {index + 1}
        </Badge>
        <Stack gap={6} style={{ flex: 1, minWidth: 0 }}>
          <Grid gap="xs" align="flex-start">
            <Grid.Col span={{ base: 12, sm: 4 }}>
              <Select
                label={label(t('visit.service'))}
                aria-label={t('visit.service')}
                data-field="service"
                placeholder={t('visit.serviceSearch')}
                data={groups}
                value={row.service === null ? null : String(row.service)}
                onChange={(value) =>
                  onService(
                    services.find((item) => String(item.id) === value) ?? null,
                    others.some((item) => String(item.id) === value),
                  )
                }
                error={marked && row.service === null}
                filter={serviceFilterWithOthers(othersHeading)}
                searchable
                selectFirstOptionOnChange
                nothingFoundMessage={t(
                  only && people.length === 1 ? 'visit.noServicesOfPerson' : 'visit.noServices',
                )}
                maxDropdownHeight={280}
              />
              {person && (
                <Anchor
                  component="button"
                  type="button"
                  size="xs"
                  mt={4}
                  onClick={() => setAllServices((value) => !value)}
                >
                  {t(allServices ? 'visit.personServices' : 'visit.allServices')}
                </Anchor>
              )}
            </Grid.Col>
            <Grid.Col span={{ base: 12, sm: 3 }}>
              <Select
                label={label(t('visit.person'))}
                aria-label={t('visit.person')}
                error={marked && row.person === null}
                data={people.map((item) => ({ value: String(item.id), label: staffName(item) }))}
                value={row.person === null ? null : String(row.person)}
                onChange={(value) =>
                  onChange({
                    person: value ? Number(value) : null,
                    autoPerson: false,
                    resource: null,
                  })
                }
                leftSection={
                  person ? <ColorSwatch color={person.color ?? '#E9ECEF'} size={12} /> : null
                }
                renderOption={({ option }) => {
                  const item = people.find((entry) => String(entry.id) === option.value)
                  const doesIt = !service || (item?.services ?? []).includes(service.id)
                  return (
                    <Group gap={6} opacity={doesIt ? 1 : 0.5}>
                      <ColorSwatch color={item?.color ?? '#E9ECEF'} size={12} />
                      {option.label}
                    </Group>
                  )
                }}
              />
            </Grid.Col>
            <Grid.Col span={{ base: 6, sm: 2 }}>
              <TimeSelect
                label={label(t('visit.time'))}
                aria-label={t('visit.time')}
                opensAt={opensAt}
                value={row.time}
                onChange={onTime}
                error={marked && row.time === null}
              />
            </Grid.Col>
            <Grid.Col span={{ base: 6, sm: 2 }}>
              <NumberInput
                label={label(t('visit.duration'))}
                aria-label={t('visit.duration')}
                value={row.minutes ?? ''}
                error={marked && !row.minutes}
                onChange={(value) =>
                  onChange({ minutes: typeof value === 'number' ? value : null })
                }
                min={5}
                max={600}
                step={5}
              />
            </Grid.Col>
            <Grid.Col span={{ base: 12, sm: 1 }}>
              {/* Level with the fields, which have a label above them in the first row. */}
              <Group gap={2} justify="flex-end" wrap="nowrap" pt={index === 0 && !isPhone ? 29 : 4}>
                {index > 0 && (
                  <ActionIcon
                    variant="subtle"
                    color="gray"
                    aria-label={t('visit.moveUp', { n: index + 1 })}
                    onClick={onMoveUp}
                  >
                    <IconArrowUp size={16} />
                  </ActionIcon>
                )}
                {count > 1 && (
                  <ActionIcon
                    variant="subtle"
                    color="red"
                    aria-label={t('visit.removeService', { n: index + 1 })}
                    onClick={onRemove}
                  >
                    <IconX size={16} />
                  </ActionIcon>
                )}
              </Group>
            </Grid.Col>
          </Grid>

          {service && offered.length > 0 && (
            <Group gap={6} role="group" aria-label={t('visitAddOns.title')}>
              <Text size="sm" fw={500}>
                {t('visitAddOns.title')}
              </Text>
              {offered.map((addOn) => (
                <Chip
                  key={addOn.addOn}
                  size="sm"
                  checked={addOn.ticked}
                  onChange={() => onChange(toggleAddOn(row, addOn, addOns))}
                >
                  <strong>{addOn.name}</strong>{' '}
                  {[
                    `+${formatPrice(addOn.price)}`,
                    addOn.minutes > 0 && `+${formatDuration(addOn.minutes)}`,
                  ]
                    .filter(Boolean)
                    .join(', ')}
                </Chip>
              ))}
            </Group>
          )}
          {keepsLength(row, addOns) && (
            <Text size="sm" c="dimmed">
              {t('visitAddOns.kept')}{' '}
              <Anchor
                component="button"
                type="button"
                size="sm"
                fw={600}
                onClick={() => onChange(withTime(row, addOns))}
              >
                {t('visitAddOns.extend')}
              </Anchor>
            </Text>
          )}

          {service && (
            <Group justify="space-between" gap="xs">
              <Group gap="xs">
                <Text size="sm" c="dimmed">
                  {row.time && end !== null
                    ? `${t('visit.until', { time: `${Math.floor(end / 60)}:${String(end % 60).padStart(2, '0')}` })} · `
                    : ''}
                  {t('visit.station')}:
                </Text>
                {!service.resource_type ? (
                  <Text size="sm">{t('visit.noStation')}</Text>
                ) : choosingStation ? (
                  <Select
                    aria-label={t('visit.station')}
                    data={typeUnits.map((unit) => ({ value: String(unit.id), label: unit.name }))}
                    value={row.resource === null ? null : String(row.resource)}
                    onChange={(value) => onChange({ resource: value ? Number(value) : null })}
                    placeholder={t('visit.stationAutomatic')}
                    clearable
                    size="xs"
                    w={200}
                  />
                ) : (
                  <>
                    <Text size="sm">
                      {station
                        ? t(row.resource ? 'visit.stationChosen' : 'visit.stationAuto', {
                            name: station.name,
                            own: own.includes(station.id) ? t('visit.ownStation') : '',
                          })
                        : '–'}
                    </Text>
                    <Anchor
                      component="button"
                      type="button"
                      size="sm"
                      onClick={() => setChoosingStation(true)}
                    >
                      {t('visit.changeStation')}
                    </Anchor>
                  </>
                )}
              </Group>
              <Text size="sm" fw={600}>
                {[
                  row.minutes ? formatDuration(row.minutes) : '',
                  row.price ? formatPrice(row.price, row.priceMax) : '',
                ]
                  .filter(Boolean)
                  .join(' · ')}
                {extras && ` + ${formatPrice(extras)}`}
                {row.ownPrice &&
                  row.price &&
                  formatPrice(row.price) !== formatPrice(service.price, service.price_max) && (
                    <Text span size="xs" c="dimmed" fw={400}>
                      {' '}
                      (
                      {t('visitPanel.catalog', {
                        price: formatPrice(service.price, service.price_max),
                      })}
                      )
                    </Text>
                  )}
              </Text>
            </Group>
          )}

          {service && last && (
            <Group gap="xs">
              <Text size="sm" c="dimmed">
                {t('visit.last', {
                  price: formatPrice(last.price),
                  minutes: last.duration_minutes,
                  day: lastDay(last, new Date()),
                })}
              </Text>
              {!sameAsLast(row, last) && (
                <Anchor
                  component="button"
                  type="button"
                  size="sm"
                  aria-label={t('visit.useLastLabel', { service: service.name })}
                  onClick={() => onChange(lastChanges(row, last))}
                >
                  {t('visit.useLast')}
                </Anchor>
              )}
            </Group>
          )}

          {karnet}

          {conflicts.map((problem) => (
            <Alert key={problem.message} color="red" variant="light" p={6}>
              <Text size="sm">
                <strong>{t('visit.cannotSave')}</strong> {problem.message}
              </Text>
            </Alert>
          ))}
          {conflicts.length > 0 && addOnMinutes(row) > 0 && !busyAnyway && (
            <Button
              variant="default"
              style={{ alignSelf: 'flex-start' }}
              onClick={() => onChange(withoutTime(row))}
            >
              {t('visitAddOns.withoutTime')}
            </Button>
          )}
          {warnings.map((warning) => (
            <Alert
              key={warning.code + warning.message}
              color="yellow"
              variant="light"
              p={6}
              icon={<IconAlertTriangle size={16} />}
            >
              <Group gap="xs" justify="space-between" wrap="nowrap">
                <Text size="sm">{warning.message}</Text>
                {SHIFT_WARNINGS.includes(warning.code) && person && onEditShift(person) && (
                  <Anchor
                    component="button"
                    type="button"
                    size="sm"
                    onClick={onEditShift(person)}
                    style={{ flex: 'none' }}
                  >
                    {t('calendar.shift.fromWarning')}
                  </Anchor>
                )}
              </Group>
            </Alert>
          ))}
        </Stack>
      </Group>
    </Paper>
  )
}
