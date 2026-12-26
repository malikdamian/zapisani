import dayjs from 'dayjs'
import {
  Alert,
  Anchor,
  Badge,
  Box,
  Center,
  Group,
  Loader,
  Menu,
  Pagination,
  Paper,
  SimpleGrid,
  Stack,
  Table,
  Text,
} from '@mantine/core'
import { IconRepeat } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { useBookingsList, useBookingsSummaryRetrieve } from '../../api/generated/bookings/bookings'
import type { Booking, Client } from '../../api/generated/model'
import { useServicesList } from '../../api/generated/services/services'
import { useStaffMembersList } from '../../api/generated/staff/staff'
import { formatDate, formatDateTime, formatMoney, formatPrice } from '../../lib/format'
import {
  serviceList,
  staffName,
  statusColor,
  visitPath,
  visitPeople,
  visitPrice,
  visitStart,
} from '../calendar/calendar'
import { useCurrentUser } from '../../auth/useMe'
import { BookAgainDialog } from '../calendar/BookAgain'
import { canBook } from '../calendar/visitForm'
import { VisitModal } from '../calendar/VisitModal'
import { MoreButton } from '../../components/MoreButton'
import { isUnpaid, splitVisits } from './clients'

// The page size of the bookings list.
const PAGE_SIZE = 50

/** The four counters of the card (mockup "Karta"). */
export function ClientCounters({ client }: { client: Client }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const summary = useBookingsSummaryRetrieve({ client: client.id })
  const data = summary.data
  const values = {
    nextVisit: data?.next_visit ? formatDateTime(data.next_visit) : t('clients.visits.none'),
    completedVisits: data ? String(data.completed) : '–',
    spent: data?.spent ? formatMoney(data.spent) : '–',
    noShows: data ? String(data.no_shows) : '–',
  }
  const counters = (['nextVisit', 'completedVisits', 'spent', 'noShows'] as const).filter(
    (key) => key !== 'spent' || me.permissions.includes('view_finance'),
  )
  return (
    <SimpleGrid cols={{ base: 2, sm: counters.length }}>
      {counters.map((key) => (
        <Paper key={key} bg="var(--mantine-color-gray-0)" p="sm">
          <Text size="xs" c="dimmed">
            {t(`clients.card.counters.${key}`)}
          </Text>
          <Text size="lg" fw={700} c={key === 'noShows' && data?.no_shows ? 'red.8' : undefined}>
            {summary.isPending ? '–' : values[key]}
          </Text>
        </Paper>
      ))}
    </SimpleGrid>
  )
}

/** The "Wizyty" tab: the visits still ahead, soonest first, then the history, newest first. */
export function ClientVisitsTab({ client }: { client: Client }) {
  const { t } = useTranslation()
  const [page, setPage] = useState(1)
  const visits = useBookingsList({ client: client.id, page })
  const rows = visits.data?.results ?? []
  const pages = Math.ceil((visits.data?.count ?? 0) / PAGE_SIZE)
  const { upcoming, history } = splitVisits(rows, new Date())
  const me = useCurrentUser()
  const [againFor, setAgainFor] = useState<Booking | null>(null)
  const [again, setAgain] = useState<{ booking: Booking; day: string } | null>(null)
  const onAgain = canBook(me) ? setAgainFor : undefined

  return (
    <Paper withBorder p="md">
      {visits.isPending ? (
        <Center p="xl">
          <Loader />
        </Center>
      ) : visits.isError ? (
        <Alert color="red">{t('clients.visits.loadFailed')}</Alert>
      ) : rows.length === 0 ? (
        <Text c="dimmed">{t('clients.visits.empty')}</Text>
      ) : (
        <Stack gap="lg">
          {upcoming.length > 0 && (
            <VisitsTable title={t('clients.visits.upcoming')} bookings={upcoming} />
          )}
          {history.length > 0 && (
            <VisitsTable title={t('clients.visits.history')} bookings={history} onAgain={onAgain} />
          )}
        </Stack>
      )}
      {pages > 1 && (
        <Group justify="center" mt="md">
          <Pagination total={pages} value={page} onChange={setPage} />
        </Group>
      )}
      <BookAgainDialog
        booking={againFor}
        onClose={() => setAgainFor(null)}
        onPick={(booking, day) => {
          setAgainFor(null)
          setAgain({ booking, day })
        }}
      />
      <VisitModal
        opened={again !== null}
        draft={again ? { again: again.booking, day: dayjs(again.day).toDate() } : {}}
        onClose={() => setAgain(null)}
      />
      {client.legacy_last_visit_at && (
        <Text size="sm" c="dimmed" mt="md">
          {t('clients.visits.legacy', {
            date: formatDate(client.legacy_last_visit_at),
            staff: client.legacy_last_staff_text || '–',
          })}
        </Text>
      )}
    </Paper>
  )
}

function VisitsTable({
  title,
  bookings,
  onAgain,
}: {
  title: string
  bookings: Booking[]
  /** "Umów ponownie" in the menu of each past visit (CAL-11). */
  onAgain?: (booking: Booking) => void
}) {
  const { t } = useTranslation()
  const services = useServicesList()
  const staff = useStaffMembersList()
  const [now] = useState(() => new Date())
  const serviceName = (id: number) => services.data?.find((item) => item.id === id)?.name ?? '–'
  const person = (id: number) => {
    const found = staff.data?.find((item) => item.id === id)
    return found ? staffName(found) : '–'
  }
  return (
    <Stack gap="xs">
      <Text fw={600}>{title}</Text>
      <Box>
        <Table verticalSpacing="xs">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('clients.visits.when')}</Table.Th>
              <Table.Th visibleFrom="sm">{t('visit.service')}</Table.Th>
              <Table.Th visibleFrom="lg">{t('visit.person')}</Table.Th>
              <Table.Th visibleFrom="sm">{t('visitPanel.status')}</Table.Th>
              <Table.Th ta="right">{t('visitPanel.price')}</Table.Th>
              {onAgain && <Table.Th w={48} aria-label={t('clients.columns.actions')} />}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {bookings.map((booking) => {
              const start = visitStart(booking)
              const price = visitPrice(booking)
              const open = isUnpaid(booking, now)
              const people = visitPeople(booking).map(person).join(', ')
              const status = (
                <Badge color={open ? 'orange' : statusColor(booking.status)} variant="light">
                  {open
                    ? t('clients.visits.unpaid')
                    : booking.cancel_reason
                      ? t(`visitPanel.cancelled.${booking.cancel_reason}`)
                      : t(`visitStatus.${booking.status}`)}
                </Badge>
              )
              return (
                <Table.Tr key={booking.id}>
                  <Table.Td>
                    {start ? (
                      <Anchor
                        component={Link}
                        to={visitPath(booking.id, start)}
                        size="sm"
                        data-touch
                      >
                        {formatDateTime(start)}
                      </Anchor>
                    ) : (
                      '–'
                    )}
                    {/* Narrower screens show the missing columns under the others (UXR-7). */}
                    <Box hiddenFrom="sm">
                      <Text size="sm">{serviceList(booking, serviceName)}</Text>
                      <Text size="xs" c="dimmed">
                        {people}
                      </Text>
                      {status}
                    </Box>
                  </Table.Td>
                  <Table.Td visibleFrom="sm">
                    {serviceList(booking, serviceName)}
                    <Text size="xs" c="dimmed" hiddenFrom="lg">
                      {people}
                    </Text>
                  </Table.Td>
                  <Table.Td visibleFrom="lg">{people}</Table.Td>
                  <Table.Td visibleFrom="sm">{status}</Table.Td>
                  <Table.Td ta="right" style={{ whiteSpace: 'nowrap' }}>
                    {formatPrice(price.price, price.priceMax)}
                  </Table.Td>
                  {onAgain && (
                    <Table.Td ta="right">
                      <Menu position="bottom-end" withinPortal>
                        <Menu.Target>
                          <MoreButton
                            label={t('clients.visits.menu', {
                              date: start ? formatDateTime(start) : '–',
                            })}
                          />
                        </Menu.Target>
                        <Menu.Dropdown>
                          <Menu.Item
                            leftSection={<IconRepeat size={16} />}
                            onClick={() => onAgain(booking)}
                          >
                            {t('again.button')}
                          </Menu.Item>
                        </Menu.Dropdown>
                      </Menu>
                    </Table.Td>
                  )}
                </Table.Tr>
              )
            })}
          </Table.Tbody>
        </Table>
      </Box>
    </Stack>
  )
}
