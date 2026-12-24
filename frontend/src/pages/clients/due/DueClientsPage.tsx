import {
  Alert,
  Anchor,
  Button,
  Center,
  Chip,
  Group,
  Loader,
  Menu,
  Pagination,
  Paper,
  Select,
  Stack,
  Text,
  Title,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { IconPhone } from '@tabler/icons-react'
import { keepPreviousData } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { DataTable } from 'mantine-datatable'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router'

import { useMessagingReturnsSummaryRetrieve } from '../../../api/generated/messaging/messaging'
import type { BookingClient, DueClient } from '../../../api/generated/model'
import { useReturnsList } from '../../../api/generated/returns/returns'
import { useServicesList } from '../../../api/generated/services/services'
import { useStaffMembersList } from '../../../api/generated/staff/staff'
import { useCurrentUser } from '../../../auth/useMe'
import { MoreButton } from '../../../components/MoreButton'
import { formatDate, formatDateTime, formatDayMonth, formatPhone } from '../../../lib/format'
import { staffName } from '../../calendar/calendar'
import { bookablePeople } from '../../calendar/visitForm'
import { type VisitDraft, VisitModal } from '../../calendar/VisitModal'
import { todayInApp } from '../../vouchers/vouchers'
import { ClientLink } from '../ClientLink'
import { clientName } from '../clients'
import { ClientsTabs } from '../ClientsTabs'
import {
  bookingDay,
  canGetSms,
  DUE_STATES,
  dueApiParams,
  type DueFilters,
  dueSearchParams,
  dueWhen,
  parseDueFilters,
} from './due'
import { ReturnSmsModal } from './ReturnSmsModal'
import { useHideClient } from './useHideClient'

/** Klienci › Czas na wizytę (RET-4, mockup "CzasNaWizyte"): who should be back and has nothing
 * booked. */
export function DueClientsPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const asCards = useMediaQuery('(max-width: 61.99em)') ?? false
  const [params, setParams] = useSearchParams()
  const filters = parseDueFilters(params)
  const change = (changes: Partial<DueFilters>) =>
    setParams(dueSearchParams({ ...filters, page: 1, ...changes }), { replace: true })
  const due = useReturnsList(dueApiParams(filters), {
    query: { placeholderData: keepPreviousData },
  })
  const staff = useStaffMembersList()
  // The visit form fills in the service only when the price list is there as it opens.
  const services = useServicesList()
  const people = bookablePeople(staff.data ?? [], me)
  const [visit, setVisit] = useState<VisitDraft | null>(null)
  const [sms, setSms] = useState<BookingClient | null>(null)
  const { hide, isPending } = useHideClient()
  const today = todayInApp()

  const person = (id: number) => {
    const found = staff.data?.find((item) => item.id === id)
    return found ? staffName(found) : ''
  }
  const row: RowTools = {
    today,
    person,
    hiding: isPending,
    canBook: services.isSuccess,
    onHide: hide,
    onSms: (item) => setSms(item.client),
    onBook: (item) => {
      const [first] = item.services
      setVisit({
        client: item.client,
        day: dayjs(bookingDay(item, today)).toDate(),
        staffMember: first.staff_member,
        service: first.service,
      })
    },
  }
  const rows = due.data?.results ?? []

  return (
    <Stack>
      <Title order={1} size="h2">
        {t('modules.clients')}
      </Title>
      <ClientsTabs active="due" />
      <Group gap="sm">
        <Chip.Group
          value={filters.state}
          onChange={(value) => change({ state: DUE_STATES.find((state) => state === value) })}
        >
          <Group gap="xs">
            {DUE_STATES.map((state) => (
              <Chip key={state} value={state}>
                {t(`clients.due.states.${state}`, { count: due.data?.counts[state] ?? 0 })}
              </Chip>
            ))}
          </Group>
        </Chip.Group>
        <Select
          aria-label={t('visit.person')}
          placeholder={t('waitlist.everyone')}
          data={people.map((item) => ({ value: String(item.id), label: staffName(item) }))}
          value={filters.person === null ? null : String(filters.person)}
          onChange={(value) => change({ person: value ? Number(value) : null })}
          clearable
          w={{ base: '100%', xs: 210 }}
        />
        <SmsResults />
      </Group>

      {due.isError ? (
        <Alert color="red">
          <Group justify="space-between">
            {t('clients.due.loadFailed')}
            <Button variant="white" color="red" size="xs" onClick={() => void due.refetch()}>
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      ) : due.isPending ? (
        <Center p="xl">
          <Loader />
        </Center>
      ) : rows.length === 0 ? (
        <Empty />
      ) : asCards ? (
        <Stack gap="sm">
          {rows.map((item) => (
            <DueCard key={item.client.id} item={item} {...row} />
          ))}
        </Stack>
      ) : (
        <DueTable rows={rows} {...row} />
      )}
      {due.data && due.data.pages > 1 && (
        <Group justify="center">
          <Pagination
            total={due.data.pages}
            value={due.data.page}
            onChange={(page) => change({ page })}
          />
        </Group>
      )}
      <ReturnSmsModal client={sms} onClose={() => setSms(null)} />
      <VisitModal opened={visit !== null} draft={visit ?? {}} onClose={() => setVisit(null)} />
    </Stack>
  )
}

type RowTools = {
  today: string
  person: (id: number) => string
  hiding: boolean
  canBook: boolean
  onHide: (item: DueClient, postpone: boolean) => void
  onSms: (item: DueClient) => void
  onBook: (item: DueClient) => void
}

function DueTable({ rows, ...tools }: RowTools & { rows: readonly DueClient[] }) {
  const { t } = useTranslation()
  return (
    <DataTable<DueClient>
      records={[...rows]}
      idAccessor="client.id"
      withTableBorder
      borderRadius="md"
      verticalSpacing="sm"
      columns={[
        {
          accessor: 'client',
          title: t('clients.columns.name'),
          render: ({ client }) => (
            <>
              <ClientLink id={client.id} size="sm" fw={600}>
                {clientName(client)}
              </ClientLink>
              <Phone phone={client.phone} />
            </>
          ),
        },
        {
          accessor: 'services',
          title: t('clients.due.columns.last'),
          render: (item) => <LastServices item={item} person={tools.person} />,
        },
        {
          accessor: 'day',
          title: t('clients.due.columns.day'),
          render: (item) => <ReturnDay item={item} today={tools.today} />,
        },
        {
          accessor: 'sms',
          title: t('clients.due.columns.sms'),
          render: (item) => <SmsState item={item} />,
        },
        {
          accessor: 'actions',
          title: '',
          textAlign: 'right',
          render: (item) => (
            <Group gap={6} justify="flex-end" wrap="nowrap">
              <Button size="xs" disabled={!tools.canBook} onClick={() => tools.onBook(item)}>
                {t('clients.due.book')}
              </Button>
              {canGetSms(item.sms.state) && (
                <Button size="xs" variant="default" onClick={() => tools.onSms(item)}>
                  {t('sendMessage.open.sms')}
                </Button>
              )}
              <RowMenu item={item} {...tools} />
            </Group>
          ),
        },
      ]}
    />
  )
}

function DueCard({ item, ...tools }: RowTools & { item: DueClient }) {
  const { t } = useTranslation()
  const { client } = item
  return (
    <Paper withBorder p="sm" radius="md">
      <Stack gap={6}>
        <Group justify="space-between" wrap="nowrap" align="flex-start">
          <ClientLink id={client.id} fw={600} c="dark">
            {clientName(client)}
          </ClientLink>
          <ReturnDay item={item} today={tools.today} right />
        </Group>
        <LastServices item={item} person={tools.person} />
        <SmsState item={item} card />
        <Group gap="xs" wrap="nowrap">
          <Button h={44} flex={1} disabled={!tools.canBook} onClick={() => tools.onBook(item)}>
            {t('clients.due.book')}
          </Button>
          {client.phone ? (
            <Button
              component="a"
              href={`tel:${client.phone}`}
              variant="default"
              h={44}
              flex={1}
              leftSection={<IconPhone size={16} />}
            >
              {t('waitlist.call')}
            </Button>
          ) : (
            <Text size="sm" c="dimmed" flex={1} ta="center">
              {t('clients.noPhone')}
            </Text>
          )}
          <RowMenu item={item} card {...tools} />
        </Group>
      </Stack>
    </Paper>
  )
}

function Phone({ phone }: { phone?: string }) {
  const { t } = useTranslation()
  return phone ? (
    <Anchor href={`tel:${phone}`} size="sm" c="dimmed" display="block">
      {formatPhone(phone)}
    </Anchor>
  ) : (
    <Text size="sm" c="dimmed">
      {t('clients.noPhone')}
    </Text>
  )
}

/** Every due service by name; the day, the person and the karnet are of the one due first. */
function LastServices({ item, person }: { item: DueClient } & Pick<RowTools, 'person'>) {
  const { t } = useTranslation()
  const [first] = item.services
  const karnet = first.package
  return (
    <div>
      <Text size="sm">{item.services.map((service) => service.service_name).join(', ')}</Text>
      <Text size="sm" c="dimmed">
        {[formatDayMonth(first.visit_day), person(first.staff_member)].filter(Boolean).join(' · ')}
      </Text>
      {karnet && (
        <Text size="sm" c="dimmed">
          {t('clients.due.karnet', { count: karnet.left, total: karnet.treatments })}
        </Text>
      )}
    </div>
  )
}

type ReturnDayProps = { item: DueClient; today: string; right?: boolean }

function ReturnDay({ item, today, right = false }: ReturnDayProps) {
  const { t } = useTranslation()
  const when = dueWhen(item.day, today)
  return (
    <div style={right ? { flex: 'none', textAlign: 'right' } : undefined}>
      <Text size="sm" fw={600} c={item.day < today ? 'red.8' : undefined}>
        {dayjs(item.day).format('D MMMM')}
      </Text>
      <Text size="sm" c="dimmed" style={{ whiteSpace: 'nowrap' }}>
        {'count' in when
          ? t(`clients.due.when.${when.key}`, { count: when.count })
          : t(`clients.due.when.${when.key}`)}
      </Text>
    </div>
  )
}

/** A card has no column title to say what the state is about. */
function SmsState({ item: { sms }, card = false }: { item: DueClient; card?: boolean }) {
  const { t } = useTranslation()
  const planned =
    sms.state === 'recent_campaign' && sms.at !== null && new Date(sms.at) > new Date()
  return (
    <Text size="sm" c={sms.state === 'no_consent' || sms.state === 'no_phone' ? 'dimmed' : ''}>
      {card && `${t('clients.due.columns.sms')}: `}
      {sms.state === 'planned'
        ? t('clients.due.sms.planned', { date: sms.at && formatDateTime(sms.at) })
        : t(`clients.due.sms.${planned ? 'plannedCampaign' : sms.state}`, {
            date: sms.at && formatDate(sms.at),
          })}
    </Text>
  )
}

/** On a card the menu also has the SMS, which has no room next to the buttons. */
type RowMenuProps = { item: DueClient; card?: boolean } & Pick<
  RowTools,
  'hiding' | 'onHide' | 'onSms'
>

function RowMenu({ item, card = false, hiding, onHide, onSms }: RowMenuProps) {
  const { t } = useTranslation()
  return (
    <Menu position="bottom-end" withinPortal width={260}>
      <Menu.Target>
        <MoreButton
          label={t('common.menu', { name: clientName(item.client) })}
          style={card ? { width: 44, height: 44 } : undefined}
        />
      </Menu.Target>
      <Menu.Dropdown>
        {card && canGetSms(item.sms.state) && (
          <Menu.Item onClick={() => onSms(item)}>{t('sendMessage.open.sms')}</Menu.Item>
        )}
        <Menu.Item disabled={hiding} onClick={() => onHide(item, true)}>
          {t('clients.due.postpone')}
        </Menu.Item>
        <Menu.Item disabled={hiding} onClick={() => onHide(item, false)}>
          {t('clients.due.skip')}
          <Text size="xs" c="dimmed">
            {t('clients.due.skipHint')}
          </Text>
        </Menu.Item>
      </Menu.Dropdown>
    </Menu>
  )
}

/** What came of the SMS of the last 30 days; nothing while none went. */
function SmsResults() {
  const { t } = useTranslation()
  const { data } = useMessagingReturnsSummaryRetrieve({
    query: { meta: { errorHandledInline: true } },
  })
  if (!data?.sent) return null
  return (
    <Text size="sm" c="dimmed" ml={{ md: 'auto' }}>
      {t('clients.due.results', { sent: data.sent, count: data.booked })}
    </Text>
  )
}

/** Says when clients appear, or that no service has an interval yet. */
function Empty() {
  const { t } = useTranslation()
  const services = useServicesList()
  const missing =
    services.data && !services.data.some((item) => !item.is_archived && item.return_weeks)
  return (
    <Paper withBorder radius="md" p="lg">
      <Stack gap={4} align="center">
        <Text fw={600}>{t('clients.due.empty')}</Text>
        <Text size="sm" c="dimmed" ta="center">
          {t(missing ? 'clients.due.noIntervals' : 'clients.due.emptyHint')}
        </Text>
        {missing && (
          <Anchor component={Link} to="/services/price-list" size="sm" fw={600}>
            {t('clients.due.setIntervals')}
          </Anchor>
        )}
      </Stack>
    </Paper>
  )
}
