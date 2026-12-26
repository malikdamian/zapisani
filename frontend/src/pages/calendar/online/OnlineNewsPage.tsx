import { Alert, Badge, Button, Center, Group, Loader, Paper, Stack, Text } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { IconChecks } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import type { Booking } from '../../../api/generated/model'
import { useStaffMembersList } from '../../../api/generated/staff/staff'
import { formatDateTime, formatPhone } from '../../../lib/format'
import { ClientLink } from '../../clients/ClientLink'
import { clientName } from '../../clients/clients'
import { staffName, visitItems, visitPath } from '../calendar'
import { CalendarHeader } from '../CalendarHeader'
import { POLL_MS } from '../sync'
import { visitStart, visitWhen } from '../visitActions'
import { DuplicateLink } from './DuplicateLink'
import { useMarkSeen, useOnlineNews } from './useOnlineNews'

/** Kalendarz › Nowe z internetu (ONL-11): what clients booked or cancelled by themselves. */
export function OnlineNewsPage() {
  const { t } = useTranslation()
  const news = useOnlineNews({ refetchInterval: POLL_MS })
  const { markSeen, isPending } = useMarkSeen()
  const isPhone = useMediaQuery('(max-width: 48em)') ?? false
  const bookings = news.data ?? []
  const markAll = bookings.length > 0 && (
    <Button
      variant="default"
      leftSection={<IconChecks size={16} />}
      loading={isPending}
      onClick={() => markSeen(bookings)}
    >
      {t('onlineNews.markAll')}
    </Button>
  )

  return (
    <Stack gap="sm">
      <CalendarHeader active="online">{!isPhone && markAll}</CalendarHeader>
      {isPhone && markAll}
      {news.isError ? (
        <Alert color="red">
          <Group justify="space-between">
            {t('onlineNews.loadFailed')}
            <Button variant="white" color="red" size="xs" onClick={() => void news.refetch()}>
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      ) : news.isPending ? (
        <Center p="xl">
          <Loader />
        </Center>
      ) : bookings.length === 0 ? (
        <Paper withBorder radius="md" p="lg">
          <Text fw={600} ta="center">
            {t('onlineNews.empty')}
          </Text>
          <Text size="sm" c="dimmed" ta="center">
            {t('onlineNews.emptyHint')}
          </Text>
        </Paper>
      ) : (
        bookings.map((booking) => (
          <NewsCard key={booking.id} booking={booking} onOpen={() => markSeen([booking])} />
        ))
      )}
    </Stack>
  )
}

function NewsCard({ booking, onOpen }: { booking: Booking; onOpen: () => void }) {
  const { t } = useTranslation()
  const staff = useStaffMembersList()
  const client = booking.client_info
  const items = visitItems(booking)
  const cancelled = booking.status === 'cancelled_client'
  const people = [...new Set(items.map((item) => item.staff_member))].flatMap((id) => {
    const person = staff.data?.find((entry) => entry.id === id)
    return person ? [staffName(person)] : []
  })
  const start = visitStart(booking)
  return (
    <Paper withBorder radius="md" p="md">
      <Group justify="space-between" align="flex-start" gap="sm">
        <Stack gap={4} style={{ flex: '1 1 260px', minWidth: 0 }}>
          <Group gap="xs">
            <Badge color={cancelled ? 'red' : 'blue'} variant="light">
              {t(cancelled ? 'onlineNews.cancelled' : 'onlineNews.new')}
            </Badge>
            <Text size="sm" c="dimmed">
              {formatDateTime((cancelled && booking.status_changed_at) || booking.created_at)}
            </Text>
          </Group>
          <Text fw={600} td={cancelled ? 'line-through' : undefined}>
            {visitWhen(booking)}
          </Text>
          <Text size="sm">
            {[items.map((item) => item.service_name).join(', '), people.join(', ')]
              .filter(Boolean)
              .join(' · ')}
          </Text>
          <Group gap="xs">
            <ClientLink id={client.id} size="sm" fw={600}>
              {clientName(client)}
            </ClientLink>
            {client.phone && (
              <Text size="sm" c="dimmed">
                {formatPhone(client.phone)}
              </Text>
            )}
          </Group>
          {booking.note && (
            <Text size="sm" style={{ overflowWrap: 'anywhere' }}>
              {t('onlineNews.message', { text: booking.note })}
            </Text>
          )}
          <DuplicateLink booking={booking} />
        </Stack>
        {start && (
          // The calendar may still have the visit as it was before, so this says what was seen.
          <Button
            component={Link}
            to={visitPath(booking.id, start)}
            variant="default"
            onClick={onOpen}
          >
            {t('onlineNews.open')}
          </Button>
        )}
      </Group>
    </Paper>
  )
}
