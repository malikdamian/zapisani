import {
  Alert,
  Anchor,
  Button,
  Checkbox,
  ColorSwatch,
  Group,
  Loader,
  Modal,
  NumberInput,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  TextInput,
  UnstyledButton,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useDebouncedValue, useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconAlertTriangle, IconPlus, IconSearch } from '@tabler/icons-react'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError, apiErrorMessages } from '../../api/client'
import {
  bookingsCheckCreate,
  useBookingsCreate,
  useBookingsFreeSlotsList,
  useBookingsPartialUpdate,
} from '../../api/generated/bookings/bookings'
import { useClientsCreate, useClientsList } from '../../api/generated/clients/clients'
import type { Booking, BookingClient, CheckRequest, Service } from '../../api/generated/model'
import { useSchedulingCalendarRetrieve } from '../../api/generated/scheduling/scheduling'
import { useServicesCategoriesList, useServicesList } from '../../api/generated/services/services'
import { useStaffMembersList } from '../../api/generated/staff/staff'
import { useStationsUnitsList } from '../../api/generated/stations/stations'
import { useCurrentUser } from '../../auth/useMe'
import {
  APP_TIME_ZONE,
  formatDateTime,
  formatDuration,
  formatPhone,
  formatPrice,
} from '../../lib/format'
import { clientName } from '../clients/clients'
import { personDay, staffName } from './calendar'
import {
  bookablePeople,
  checkRequest,
  defaultPerson,
  endLabel,
  missingFields,
  nameFromSearch,
  nearestStarts,
  phoneFromSearch,
  serviceGroups,
  timeOptions,
} from './visitForm'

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
}

type Props = {
  opened: boolean
  draft: VisitDraft
  onClose: () => void
  onSaved?: (booking: Booking) => void
}

/** "Nowa wizyta" (CAL-3), built from the mockup `NowaWizyta`. */
export function VisitModal({ opened, draft, onClose, onSaved }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={t(draft.booking ? 'visit.editTitle' : 'visit.title')}
      size="lg"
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
  const queryClient = useQueryClient()
  const staff = useStaffMembersList()
  const people = bookablePeople(staff.data ?? [], me)
  const units = useStationsUnitsList()
  const editing = draft.booking
  const first = editing?.items[0]
  const start = first ? new Date(first.starts_at) : draft.start
  const services = useServicesList()
  const [client, setClient] = useState<VisitClient | null>(
    editing?.client_info ?? draft.client ?? null,
  )
  const [newClient, setNewClient] = useState<NewClient | null>(
    draft.newClient ? { ...EMPTY_CLIENT, ...draft.newClient } : null,
  )
  const [serviceId, setServiceId] = useState<number | null>(first?.service ?? null)
  const service = services.data?.find((item) => item.id === serviceId) ?? null
  const [picked, setPerson] = useState<number | null>(
    first?.staff_member ?? draft.staffMember ?? null,
  )
  const [day, setDay] = useState(
    start
      ? dayjs(start).tz(APP_TIME_ZONE).format('YYYY-MM-DD')
      : dayjs(draft.day).format('YYYY-MM-DD'),
  )
  // A clicked column, else the logged-in person if she works that day, else the first one working.
  const schedule = useSchedulingCalendarRetrieve({ start: day, end: day })
  const works = (id: number) => personDay(schedule.data, id, day).hours.length > 0
  const person =
    picked !== null && people.some((item) => item.id === picked)
      ? picked
      : defaultPerson(people, me, works)
  const [time, setTime] = useState<string | null>(
    start ? dayjs(start).tz(APP_TIME_ZONE).format('HH:mm') : null,
  )
  const [minutes, setMinutes] = useState<number | null>(first?.duration_minutes ?? null)
  const [resource, setResource] = useState<number | null>(first?.resource ?? null)
  const [choosingStation, setChoosingStation] = useState(false)
  const [note, setNote] = useState(editing?.note ?? '')
  const [override, setOverride] = useState(false)
  const [errors, setErrors] = useState<string[]>([])
  const createClient = useClientsCreate({ mutation: { meta: { errorHandledInline: true } } })
  const createBooking = useBookingsCreate({ mutation: { meta: { errorHandledInline: true } } })
  const updateBooking = useBookingsPartialUpdate({
    mutation: { meta: { errorHandledInline: true } },
  })

  const choice = checkRequest({ service, person, day, time, minutes, resource })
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
  const conflicts = plan?.conflicts ?? []
  const warnings = plan?.warnings ?? []
  const mayOverride = me.permissions.includes('override_booking_rules')
  const planned = plan?.items[0]
  const own = staff.data?.find((item) => item.id === person)?.stations ?? []
  const typeUnits = (units.data ?? []).filter(
    (unit) => unit.resource_type === service?.resource_type && !unit.is_archived,
  )
  const station = typeUnits.find((unit) => unit.id === (resource ?? planned?.resource))

  const resetCheck = () => setOverride(false)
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
    service: service !== null,
    person: person !== null,
    time: time !== null,
  })
  const [triedSaving, setTriedSaving] = useState(false)
  // Opened from the button, not a slot: the nearest free starts of the chosen person.
  const fromButton = !editing && !draft.start
  const slots = useBookingsFreeSlotsList(
    {
      staff_member: person ?? 0,
      service: service?.id ?? 0,
      date: day,
      duration_minutes: minutes ?? undefined,
    },
    {
      query: {
        enabled: fromButton && person !== null && service !== null,
        meta: { errorHandledInline: true },
      },
    },
  )
  const suggestions = nearestStarts(
    (slots.data ?? []).map((slot) => slot.starts_at),
    new Date(),
  )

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
          when: formatDateTime(booking.items[0].starts_at),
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
      <ClientSection
        client={client}
        onClient={setClient}
        newClient={newClient}
        onNewClient={setNewClient}
      />
      <ServiceSection
        service={service}
        person={staff.data?.find((item) => item.id === person)}
        onService={(picked) => {
          setServiceId(picked?.id ?? null)
          setMinutes(picked?.duration_minutes ?? null)
          setResource(null)
          setChoosingStation(false)
          resetCheck()
        }}
      />

      <Stack gap={6}>
        <Text size="sm" fw={500}>
          {t('visit.person')}
        </Text>
        <Group gap="xs">
          {people.map((item) => {
            const selected = item.id === person
            const doesIt = !service || (item.services ?? []).includes(service.id)
            return (
              <Button
                key={item.id}
                variant={selected ? 'light' : 'default'}
                leftSection={<ColorSwatch color={item.color ?? '#E9ECEF'} size={12} />}
                style={{ opacity: doesIt || selected ? 1 : 0.45 }}
                aria-pressed={selected}
                onClick={() => {
                  setPerson(item.id)
                  setResource(null)
                  resetCheck()
                }}
              >
                {staffName(item)}
              </Button>
            )
          })}
        </Group>
      </Stack>

      <SimpleGrid cols={{ base: 2, sm: 4 }} style={{ alignItems: 'end' }}>
        <DatePickerInput
          label={t('visit.day')}
          value={day}
          onChange={(value) => {
            if (value) setDay(dayjs(value).format('YYYY-MM-DD'))
            resetCheck()
          }}
          valueFormat="dd DD.MM.YYYY"
        />
        <Select
          label={t('visit.time')}
          data={TIMES}
          value={time}
          onChange={(value) => {
            setTime(value)
            resetCheck()
          }}
          searchable
          maxDropdownHeight={240}
        />
        <NumberInput
          label={t('visit.duration')}
          value={minutes ?? ''}
          onChange={(value) => {
            setMinutes(typeof value === 'number' ? value : null)
            resetCheck()
          }}
          min={5}
          max={600}
          step={5}
        />
        <Text size="sm" pb={8}>
          {time && minutes ? t('visit.until', { time: endLabel(day, time, minutes) }) : ''}
        </Text>
      </SimpleGrid>
      {fromButton && suggestions.length > 0 && (
        <Group gap={6}>
          <Text size="sm" c="dimmed">
            {t('visit.freeTimes')}
          </Text>
          {suggestions.map((start) => (
            <Button
              key={start}
              size="compact-sm"
              variant={start === time ? 'light' : 'default'}
              onClick={() => {
                setTime(start)
                resetCheck()
              }}
            >
              {start}
            </Button>
          ))}
        </Group>
      )}

      {service && (
        <Group gap="xs">
          <Text size="sm" c="dimmed">
            {t('visit.station')}:
          </Text>
          {!service.resource_type ? (
            <Text size="sm">{t('visit.noStation')}</Text>
          ) : choosingStation ? (
            <Select
              aria-label={t('visit.station')}
              data={typeUnits.map((unit) => ({ value: String(unit.id), label: unit.name }))}
              value={resource === null ? null : String(resource)}
              onChange={(value) => {
                setResource(value ? Number(value) : null)
                resetCheck()
              }}
              placeholder={t('visit.stationAutomatic')}
              clearable
              size="xs"
              w={200}
            />
          ) : (
            <>
              <Text size="sm">
                {station
                  ? t(resource ? 'visit.stationChosen' : 'visit.stationAuto', {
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
      )}

      <TextInput
        aria-label={t('visit.note')}
        placeholder={t('visit.note')}
        value={note}
        onChange={(event) => setNote(event.currentTarget.value)}
      />

      {body && check.isFetching && !plan && <Loader size="sm" />}
      {conflicts.map((message) => (
        <Alert key={message} color="red" variant="light">
          <Text size="sm">
            <strong>{t('visit.cannotSave')}</strong> {message}
          </Text>
        </Alert>
      ))}
      {warnings.map((warning) => (
        <Alert key={warning.code + warning.message} color="yellow" variant="light">
          <Text size="sm">{warning.message}</Text>
        </Alert>
      ))}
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
      <Group justify="flex-end">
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
                  <Text size="sm" c="dimmed">
                    {item.phone ? formatPhone(item.phone) : ''}
                  </Text>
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

function ServiceSection({
  service,
  person,
  onService,
}: {
  service: Service | null
  person: { services?: number[] } | undefined
  onService: (service: Service | null) => void
}) {
  const { t } = useTranslation()
  const categories = useServicesCategoriesList()
  const services = useServicesList()
  const [search, setSearch] = useState('')
  const [all, setAll] = useState(false)
  const only = !all && person?.services?.length ? person.services : undefined
  const groups = serviceGroups(categories.data ?? [], services.data ?? [], search, only)
  const categoryName = (id: number) => categories.data?.find((item) => item.id === id)?.name ?? ''

  if (service) {
    return (
      <Stack gap={6}>
        <Text size="sm" fw={500}>
          {t('visit.service')}
        </Text>
        <Paper withBorder p="sm">
          <Group justify="space-between" wrap="nowrap">
            <div>
              <Text fw={600}>{service.name}</Text>
              <Text size="sm" c="dimmed">
                {[
                  categoryName(service.category),
                  service.duration_minutes ? formatDuration(service.duration_minutes) : '',
                  formatPrice(service.price, service.price_max),
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </Text>
            </div>
            <Button variant="default" size="xs" onClick={() => onService(null)}>
              {t('visit.change')}
            </Button>
          </Group>
        </Paper>
      </Stack>
    )
  }

  return (
    <Stack gap={6}>
      <Group justify="space-between" align="flex-end">
        <TextInput
          label={t('visit.service')}
          placeholder={t('visit.serviceSearch')}
          leftSection={<IconSearch size={16} />}
          value={search}
          onChange={(event) => setSearch(event.currentTarget.value)}
          style={{ flex: 1 }}
        />
        {person?.services?.length ? (
          <Switch
            label={t('visit.allServices')}
            checked={all}
            onChange={(event) => setAll(event.currentTarget.checked)}
            mb={8}
          />
        ) : null}
      </Group>
      <Paper withBorder mah={240} style={{ overflowY: 'auto' }}>
        {groups.length === 0 ? (
          <Text size="sm" c="dimmed" p="xs">
            {t('visit.noServices')}
          </Text>
        ) : (
          groups.map((group) => (
            <Stack key={group.category.id} gap={0}>
              <Text size="xs" fw={700} c="dimmed" tt="uppercase" px="xs" pt="xs">
                {group.category.name}
              </Text>
              {group.services.map((item) => (
                <UnstyledButton key={item.id} px="xs" py={6} onClick={() => onService(item)}>
                  <Group justify="space-between" wrap="nowrap">
                    <Text size="sm">{item.name}</Text>
                    <Text size="sm" c="dimmed" style={{ flex: 'none' }}>
                      {[
                        item.duration_minutes ? formatDuration(item.duration_minutes) : '',
                        formatPrice(item.price, item.price_max),
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                    </Text>
                  </Group>
                </UnstyledButton>
              ))}
            </Stack>
          ))
        )}
      </Paper>
    </Stack>
  )
}
