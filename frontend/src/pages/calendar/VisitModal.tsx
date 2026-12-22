import {
  ActionIcon,
  Alert,
  Anchor,
  Badge,
  Button,
  Checkbox,
  ColorSwatch,
  type ComboboxItem,
  type ComboboxItemGroup,
  Grid,
  Group,
  Loader,
  Modal,
  NumberInput,
  type OptionsFilter,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  UnstyledButton,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useDebouncedValue, useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconAlertTriangle, IconArrowUp, IconPlus, IconSearch, IconX } from '@tabler/icons-react'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError, apiErrorMessages } from '../../api/client'
import {
  useBookingsLastServicesList,
  bookingsCheckCreate,
  useBookingsCalendarList,
  useBookingsCreate,
  useBookingsFreeSlotsList,
  useBookingsPartialUpdate,
} from '../../api/generated/bookings/bookings'
import { useClientsCreate, useClientsList } from '../../api/generated/clients/clients'
import type {
  Booking,
  BookingClient,
  CheckRequest,
  LastService,
  Plan,
  Service,
  StaffMember,
} from '../../api/generated/model'
import { useSchedulingCalendarRetrieve } from '../../api/generated/scheduling/scheduling'
import { useServicesCategoriesList, useServicesList } from '../../api/generated/services/services'
import { useStaffMembersList } from '../../api/generated/staff/staff'
import { useStationsUnitsList } from '../../api/generated/stations/stations'
import { useCurrentUser } from '../../auth/useMe'
import {
  APP_TIME_ZONE,
  formatDate,
  formatDateTime,
  formatDuration,
  formatPhone,
  formatPrice,
} from '../../lib/format'
import { clientName } from '../clients/clients'
import { isActive, staffName, visitStart } from './calendar'
import {
  lastChanges,
  lastDay,
  sameAsLast,
  addRow,
  bookablePeople,
  type BusySpan,
  changeRow,
  checkRequest,
  choosePerson,
  defaultPerson,
  fold,
  missingFields,
  moveRowUp,
  nameFromSearch,
  nearestStarts,
  phoneFromSearch,
  removeRow,
  rowEnd,
  rowsOf,
  againRows,
  rowServiceIds,
  serviceGroups,
  type ServiceRow,
  timeOptions,
  toMinutes,
  visitSummary,
  worksBetween,
} from './visitForm'
import { ShiftDayModal, type ShiftTarget } from './ShiftDayModal'
import { canEdit } from '../staff/schedule/schedule'

/** What the form starts with: an empty slot gives the person and the time, a card the client,
 * and a visit being edited everything. */
export type VisitDraft = {
  staffMember?: number
  start?: Date
  /** Only the day, e.g. from the "Nowa wizyta" button of a day that is not today. */
  day?: Date
  client?: VisitClient
  booking?: Booking
  /** A client to add, e.g. with the number typed in the quick search. */
  newClient?: Partial<NewClient>
  /** "Przenieś" on the phone: the visit's form with free starts for the whole visit. */
  moving?: boolean
  /** "Umów ponownie" (CAL-11): a new visit like this one, on ``day``. */
  again?: Booking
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
  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={t(draft.moving ? 'move.title' : draft.booking ? 'visit.editTitle' : 'visit.title')}
      size="xl"
      fullScreen={isPhone}
    >
      {opened && (
        <VisitForm
          draft={draft}
          onCancel={onClose}
          onSaved={(booking) => {
            onClose()
            onSaved?.(booking)
          }}
        />
      )}
    </Modal>
  )
}

/** What the form needs of a client: a card's, a search result's or a visit's client. */
type VisitClient = BookingClient

type NewClient = {
  first_name: string
  last_name: string
  phone: string
  email: string
  alert: string
  sms: boolean
  marketing: boolean
}

const TIMES = timeOptions()
const EMPTY_CLIENT: NewClient = {
  first_name: '',
  last_name: '',
  phone: '',
  email: '',
  alert: '',
  sms: true,
  marketing: false,
}

function firstRow(draft: VisitDraft): ServiceRow {
  return {
    key: 0,
    service: null,
    person: draft.staffMember ?? null,
    autoPerson: false,
    time: draft.start ? dayjs(draft.start).tz(APP_TIME_ZONE).format('HH:mm') : null,
    minutes: null,
    resource: null,
    price: null,
    priceMax: null,
  }
}

/** Minutes from the first row's start to the last end, or null while a row has no time. */
function visitSpan(rows: readonly ServiceRow[]): number | null {
  const ends = rows.map(rowEnd)
  const first = rows[0]?.time
  if (!first || ends.some((end) => end === null)) return null
  return Math.max(...(ends as number[])) - toMinutes(first)
}

/** Minutes of ``day`` in the salon, or null for a moment on another day. */
function minuteOfDay(moment: string, day: string): number | null {
  const local = dayjs(moment).tz(APP_TIME_ZONE)
  return local.format('YYYY-MM-DD') === day ? local.hour() * 60 + local.minute() : null
}

function VisitForm({
  draft,
  onCancel,
  onSaved,
}: {
  draft: VisitDraft
  onCancel: () => void
  onSaved: (booking: Booking) => void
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
        ? againRows(draft.again, services.data ?? [])
        : [firstRow(draft)],
  )
  const nextKey = useRef(rows.length)
  const schedule = useSchedulingCalendarRetrieve({ start: day, end: day })
  const dayVisits = useBookingsCalendarList({ start: day, end: day })
  const works = (id: number) =>
    (schedule.data?.shifts ?? []).some((shift) => shift.staff_member === id && shift.date === day)
  // Without a clicked column the first row goes to the logged-in person if she works that day,
  // else to the first one working; a person the user may not book for is never kept.
  const bookable = (id: number | null) => id !== null && people.some((item) => item.id === id)
  const resolved = rows.map((row, index) => ({
    ...row,
    person: bookable(row.person)
      ? row.person
      : index === 0
        ? defaultPerson(people, me, works)
        : null,
  }))
  const [note, setNote] = useState(editing?.note ?? '')
  const [override, setOverride] = useState(false)
  const [errors, setErrors] = useState<string[]>([])
  const lastServices = useBookingsLastServicesList(
    { client: client?.id ?? 0 },
    { query: { enabled: client !== null } },
  )
  const createClient = useClientsCreate({ mutation: { meta: { errorHandledInline: true } } })
  const createBooking = useBookingsCreate({ mutation: { meta: { errorHandledInline: true } } })
  const updateBooking = useBookingsPartialUpdate({
    mutation: { meta: { errorHandledInline: true } },
  })

  const choice = checkRequest(day, resolved)
  // A visit being moved must not clash with itself.
  const body = choice && editing ? { ...choice, booking: editing.id } : choice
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
  })
  const [triedSaving, setTriedSaving] = useState(false)
  // Opened from the button, not a slot: the nearest free starts of the first service.
  // and when moving or booking a visit again, the free starts for all of it.
  const fromButton = (!editing && !draft.start) || Boolean(draft.moving)
  const wholeVisit = Boolean(draft.moving || draft.again)
  // Booking again keeps the hour; the free starts show only when it is not free (CAL-11).
  const showStarts = fromButton && (!draft.again || conflicts.length > 0 || warnings.length > 0)
  const first = resolved[0]
  const slots = useBookingsFreeSlotsList(
    {
      staff_member: first.person ?? 0,
      service: first.service ?? 0,
      date: day,
      duration_minutes: (wholeVisit ? visitSpan(resolved) : first.minutes) ?? undefined,
    },
    {
      query: {
        enabled: showStarts && first.person !== null && first.service !== null,
        meta: { errorHandledInline: true },
      },
    },
  )
  const suggestions = nearestStarts(
    (slots.data ?? []).map((slot) => slot.starts_at),
    new Date(),
  )
  const summary = visitSummary(resolved)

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

  const pickService = (index: number, service: Service | null) => {
    const row = resolved[index]
    const minutes = service?.duration_minutes ?? null
    let person = row.person
    if (service && row.autoPerson && row.time !== null) {
      const from = toMinutes(row.time)
      const to = from + (minutes ?? 0)
      person = choosePerson(
        service.id,
        index > 0 ? resolved[index - 1].person : row.person,
        people,
        from,
        to,
        (id) => worksBetween(schedule.data, id, day, from, to),
        busyBefore(index),
      )
    }
    update(
      changeRow(rows, index, {
        service: service?.id ?? null,
        minutes,
        person,
        resource: null,
        price: service?.price ?? null,
        priceMax: service?.price_max ?? null,
        ownPrice: false,
      }),
    )
  }

  const save = async () => {
    if (!body) return
    setErrors([])
    try {
      let chosen = client
      if (!chosen && newClient) {
        chosen = await createClient.mutateAsync({
          data: {
            first_name: newClient.first_name.trim(),
            last_name: newClient.last_name.trim(),
            phone: newClient.phone.trim(),
            email: newClient.email.trim(),
            alert: newClient.alert.trim(),
            consents: [
              ...(newClient.sms ? [{ channel: 'sms', purpose: 'notifications' } as const] : []),
              ...(newClient.marketing ? [{ channel: 'sms', purpose: 'marketing' } as const] : []),
            ].map((kind) => ({ ...kind, granted: true, source: 'reception' as const })),
          },
        })
        // A failed visit then keeps the client instead of adding her twice.
        setClient(chosen)
        setNewClient(null)
        void queryClient.invalidateQueries({
          predicate: (query) => String(query.queryKey[0]).startsWith('/api/clients/'),
        })
      }
      if (!chosen) return
      const data = { client: chosen.id, note, items: body.items, accept_warnings: override }
      const booking = editing
        ? await updateBooking.mutateAsync({
            id: editing.id,
            data: { ...data, version: editing.version },
          })
        : await createBooking.mutateAsync({ data })
      await queryClient.invalidateQueries({
        predicate: (query) => String(query.queryKey[0]).startsWith('/api/bookings/'),
      })
      notifications.show({
        color: 'green',
        message: t('visit.saved', {
          client: clientName(chosen),
          when: formatDateTime(visitStart(booking) ?? ''),
        }),
      })
      onSaved(booking)
    } catch (problem) {
      if (problem instanceof ApiError && problem.status === 409) {
        setErrors([t('visitPanel.changedMeanwhile')])
        void queryClient.invalidateQueries({
          predicate: (query) => String(query.queryKey[0]).startsWith('/api/bookings/'),
        })
        return
      }
      const messages = apiErrorMessages(problem)
      const found = [messages.message, ...Object.values(messages.fields)].filter(
        (text): text is string => Boolean(text),
      )
      setErrors(found.length ? found : [t('errors.generic')])
      void check.refetch()
      // The slot may have just been taken on another device: show the calendar as it is now.
      void queryClient.invalidateQueries({
        predicate: (query) => String(query.queryKey[0]).startsWith('/api/bookings/'),
      })
    }
  }

  return (
    <Stack>
      <ShiftDayModal target={shiftTarget} onClose={() => setShiftTarget(null)} />
      {draft.again && (
        <Text size="sm" c="dimmed">
          {t('again.from', { date: formatDate(visitStart(draft.again) ?? '') })}
        </Text>
      )}
      <ClientSection
        client={client}
        onClient={setClient}
        newClient={newClient}
        onNewClient={setNewClient}
      />

      <Group gap="sm" align="flex-end">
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
        {showStarts && suggestions.length > 0 && (
          <Group gap={6} pb={6}>
            <Text size="sm" c="dimmed">
              {t(wholeVisit ? 'visit.freeTimesVisit' : 'visit.freeTimes')}
            </Text>
            {suggestions.map((start) => (
              <Button
                key={start}
                size="compact-sm"
                variant={start === first.time ? 'light' : 'default'}
                onClick={() => update(changeRow(rows, 0, { time: start }))}
              >
                {start}
              </Button>
            ))}
          </Group>
        )}
      </Group>

      <Stack gap="xs">
        {resolved.map((row, index) => (
          <ServiceRowFields
            key={row.key}
            row={row}
            index={index}
            count={resolved.length}
            people={people}
            services={services.data ?? []}
            plan={plan}
            last={
              client ? lastServices.data?.find((item) => item.service === row.service) : undefined
            }
            onService={(service) => pickService(index, service)}
            onChange={(changes) => update(changeRow(rows, index, changes))}
            onMoveUp={() => update(moveRowUp(rows, index))}
            onRemove={() => update(removeRow(rows, index))}
            onEditShift={(person) =>
              canEdit(me, person) ? () => setShiftTarget({ person, day }) : undefined
            }
          />
        ))}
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

      {triedSaving && missing.length > 0 && (
        <Text size="sm" c="red" ta="right">
          {t('visit.missing', {
            fields: missing.map((field) => t(`visit.missingFields.${field}`)).join(', '),
          })}
        </Text>
      )}
      <Group
        justify="space-between"
        py="sm"
        // The save button stays in sight however many services the visit has (FIX-2).
        style={{
          position: 'sticky',
          bottom: 0,
          zIndex: 2,
          background: 'var(--mantine-color-body)',
          borderTop: '1px solid var(--mantine-color-default-border)',
        }}
      >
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
        <Group>
          <Button variant="default" onClick={onCancel}>
            {t('common.cancel')}
          </Button>
          <Button
            onClick={() => {
              if (missing.length > 0) setTriedSaving(true)
              else void save()
            }}
            disabled={missing.length === 0 && !ready}
            loading={createClient.isPending || createBooking.isPending || updateBooking.isPending}
          >
            {t(editing ? 'visit.saveChanges' : 'visit.save')}
          </Button>
        </Group>
      </Group>
    </Stack>
  )
}

function ClientSection({
  client,
  onClient,
  newClient,
  onNewClient,
}: {
  client: VisitClient | null
  onClient: (client: VisitClient | null) => void
  newClient: NewClient | null
  onNewClient: (client: NewClient | null) => void
}) {
  const { t } = useTranslation()
  const [search, setSearch] = useState('')
  const [query] = useDebouncedValue(search.trim(), 250)
  const found = useClientsList(
    { search: query, is_archived: false, page_size: 5 },
    { query: { enabled: !client && query.length >= 2 } },
  )
  const phone = phoneFromSearch(search)
  const edit = (changes: Partial<NewClient>) =>
    newClient && onNewClient({ ...newClient, ...changes })

  if (client) {
    return (
      <Stack gap={6}>
        <Text size="sm" fw={500}>
          {t('visit.client')}
        </Text>
        <Paper withBorder p="sm">
          <Group justify="space-between" wrap="nowrap">
            <div>
              <Text fw={600}>{clientName(client)}</Text>
              <Text size="sm" c="dimmed">
                {client.phone ? formatPhone(client.phone) : t('clients.noPhone')}
              </Text>
            </div>
            <Button variant="default" size="xs" onClick={() => onClient(null)}>
              {t('visit.change')}
            </Button>
          </Group>
        </Paper>
        {client.alert && (
          <Alert color="orange" variant="light" icon={<IconAlertTriangle size={16} />}>
            <Text size="sm">
              <strong>{t('visit.alert')}</strong> {client.alert}
            </Text>
          </Alert>
        )}
      </Stack>
    )
  }

  if (newClient) {
    return (
      <Stack gap={6}>
        <Text size="sm" fw={500}>
          {t('visit.newClient')}
        </Text>
        <Paper withBorder p="sm">
          <Stack gap="xs">
            <SimpleGrid cols={2}>
              <TextInput
                label={t('clients.form.firstName')}
                value={newClient.first_name}
                onChange={(event) => edit({ first_name: event.currentTarget.value })}
                required
                data-autofocus
              />
              <TextInput
                label={t('clients.form.lastName')}
                value={newClient.last_name}
                onChange={(event) => edit({ last_name: event.currentTarget.value })}
              />
              <TextInput
                label={t('clients.form.phone')}
                value={newClient.phone}
                onChange={(event) => edit({ phone: event.currentTarget.value })}
                required
              />
              <TextInput
                label={t('clients.form.email')}
                value={newClient.email}
                onChange={(event) => edit({ email: event.currentTarget.value })}
              />
            </SimpleGrid>
            <TextInput
              label={t('clients.form.alert')}
              value={newClient.alert}
              onChange={(event) => edit({ alert: event.currentTarget.value })}
            />
            <Group justify="space-between">
              <Group gap="md">
                <Checkbox
                  label={t('visit.smsConsent')}
                  checked={newClient.sms}
                  onChange={(event) => edit({ sms: event.currentTarget.checked })}
                />
                <Checkbox
                  label={t('visit.marketingConsent')}
                  checked={newClient.marketing}
                  onChange={(event) => edit({ marketing: event.currentTarget.checked })}
                />
              </Group>
              <Button variant="default" size="xs" onClick={() => onNewClient(null)}>
                {t('common.cancel')}
              </Button>
            </Group>
          </Stack>
        </Paper>
      </Stack>
    )
  }

  return (
    <Stack gap={6}>
      <TextInput
        label={t('visit.client')}
        placeholder={t('visit.clientSearch')}
        leftSection={<IconSearch size={16} />}
        value={search}
        onChange={(event) => setSearch(event.currentTarget.value)}
        data-autofocus
      />
      {query.length >= 2 && (
        <Paper withBorder>
          <Stack gap={0}>
            {(found.data?.results ?? []).map((item) => (
              <UnstyledButton key={item.id} p="xs" onClick={() => onClient(item)}>
                <Group justify="space-between" wrap="nowrap">
                  <Text size="sm" fw={500}>
                    {clientName(item)}
                  </Text>
                  <Group gap="sm" wrap="nowrap">
                    <Text size="sm" c="dimmed">
                      {item.phone ? formatPhone(item.phone) : ''}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {t('visit.clientVisits', { count: item.visit_count })}
                    </Text>
                  </Group>
                </Group>
              </UnstyledButton>
            ))}
            <UnstyledButton
              p="xs"
              onClick={() =>
                onNewClient({
                  ...nameFromSearch(search),
                  phone,
                  email: '',
                  alert: '',
                  sms: true,
                  marketing: false,
                })
              }
            >
              <Group gap={6}>
                <IconPlus size={16} />
                <Text size="sm" c="brand.7" fw={500}>
                  {phone ? t('visit.newClientWithPhone', { phone }) : t('visit.newClient')}
                </Text>
              </Group>
            </UnstyledButton>
          </Stack>
        </Paper>
      )}
    </Stack>
  )
}

const SHIFT_WARNINGS: readonly string[] = ['no_shift', 'outside_shift']

/** Search by the service's or its category's name, without Polish letters ("pedi", "zel"). */
const serviceFilter: OptionsFilter = ({ options, search }) => {
  const wanted = fold(search.trim())
  if (!wanted) return options
  return (options as ComboboxItemGroup<ComboboxItem>[])
    .map((group) =>
      fold(String(group.group)).includes(wanted)
        ? group
        : { ...group, items: group.items.filter((item) => fold(item.label).includes(wanted)) },
    )
    .filter((group) => group.items.length > 0)
}

function ServiceRowFields({
  row,
  index,
  count,
  people,
  services,
  plan,
  last,
  onService,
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
  plan: Plan | undefined
  /** What the client had the last time she had this service (UX-4). */
  last: LastService | undefined
  onService: (service: Service | null) => void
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
  const groups = serviceGroups(categories.data ?? [], services, '', only).map((group) => ({
    group: group.category.name,
    items: group.services.map((item) => ({ value: String(item.id), label: item.name })),
  }))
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
                placeholder={t('visit.serviceSearch')}
                data={groups}
                value={row.service === null ? null : String(row.service)}
                onChange={(value) =>
                  onService(services.find((item) => String(item.id) === value) ?? null)
                }
                filter={serviceFilter}
                searchable
                nothingFoundMessage={t(only ? 'visit.noServicesOfPerson' : 'visit.noServices')}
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
              <Select
                label={label(t('visit.time'))}
                aria-label={t('visit.time')}
                data={TIMES}
                value={row.time}
                onChange={(value) => onChange({ time: value })}
                searchable
                maxDropdownHeight={240}
              />
            </Grid.Col>
            <Grid.Col span={{ base: 6, sm: 2 }}>
              <NumberInput
                label={label(t('visit.duration'))}
                aria-label={t('visit.duration')}
                value={row.minutes ?? ''}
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
                  onClick={() => onChange(lastChanges(last))}
                >
                  {t('visit.useLast')}
                </Anchor>
              )}
            </Group>
          )}

          {conflicts.map((problem) => (
            <Alert key={problem.message} color="red" variant="light" p={6}>
              <Text size="sm">
                <strong>{t('visit.cannotSave')}</strong> {problem.message}
              </Text>
            </Alert>
          ))}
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
