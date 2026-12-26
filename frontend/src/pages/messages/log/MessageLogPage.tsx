import {
  Alert,
  Anchor,
  Badge,
  Box,
  Button,
  Chip,
  Group,
  Pagination,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Skeleton,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconAlertTriangle, IconSearch } from '@tabler/icons-react'
import { keepPreviousData, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { Fragment, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { visitPath } from '../../calendar/calendar'
import { apiErrorMessages } from '../../../api/client'
import {
  useMessagingMessagesCancelCreate,
  useMessagingMessagesList,
  useMessagingMessagesResendCreate,
  useMessagingSummaryRetrieve,
} from '../../../api/generated/messaging/messaging'
import type {
  LogMessage,
  MessagingMessagesListChannel,
  MessagingMessagesListKindItem,
  MessagingSummary,
} from '../../../api/generated/model'
import { formatMoney, formatNumber, formatPhone } from '../../../lib/format'
import { clientName } from '../../clients/clients'
import { MESSAGE_COLORS, useMessageLabels } from '../messageLabels'
import { messageTime } from '../messaging'
import {
  nearDay,
  RANGES,
  type Range,
  rangeDates,
  type RowAction,
  rowActions,
  STATUS_FILTERS,
  type StatusFilter,
} from './messageLog'

const KINDS: MessagingMessagesListKindItem[] = [
  'reminder',
  'after_visit',
  'care',
  'moved',
  'cancelled',
  'manual',
  'campaign',
  'phone_code',
]
const PAGE_SIZE = 50

/** SMS i e-mail > Wiadomości: the log of every message (mockup Wiadomosci.dc.html). */
export function MessageLogPage() {
  const { t } = useTranslation()
  const [range, setRange] = useState<Range>('today')
  const [status, setStatus] = useState<StatusFilter>('all')
  const [kind, setKind] = useState<MessagingMessagesListKindItem | null>(null)
  const [channel, setChannel] = useState<MessagingMessagesListChannel | null>(null)
  const [search, setSearch] = useState('')
  const [typed] = useDebouncedValue(search.trim(), 300)
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState<number | null>(null)
  const today = dayjs()
  const params = {
    ...rangeDates(range, today),
    status: STATUS_FILTERS[status],
    ...(kind ? { kind: [kind] } : {}),
    ...(channel ? { channel } : {}),
    ...(typed ? { search: typed } : {}),
    page,
    page_size: PAGE_SIZE,
  }
  const messages = useMessagingMessagesList(params, {
    query: { placeholderData: keepPreviousData },
  })
  const summary = useMessagingSummaryRetrieve()
  // A new filter starts from the first page.
  const filtered =
    <T,>(set: (value: T) => void) =>
    (value: T) => {
      set(value)
      setPage(1)
    }
  const monthName = today.format('MMMM')

  return (
    <Stack gap="md">
      <SummaryCards summary={summary.data} loading={summary.isPending} />
      {summary.data?.balance_low && (
        <Alert color="orange" variant="light" icon={<IconAlertTriangle size={16} />}>
          {t('messageLog.lowBalance', { count: summary.data.balance_sms ?? 0 })}
        </Alert>
      )}
      {summary.data?.booking_codes_used_up && (
        <Alert color="orange" variant="light" icon={<IconAlertTriangle size={16} />}>
          {t('messageLog.codesUsedUp')}
        </Alert>
      )}
      <Group gap="sm" wrap="wrap">
        <SegmentedControl
          value={range}
          onChange={filtered((value: string) => setRange(value as Range))}
          data={RANGES.map((value) => ({
            value,
            label:
              value === 'month'
                ? monthName.charAt(0).toUpperCase() + monthName.slice(1)
                : t(`messageLog.ranges.${value}`),
          }))}
        />
        <Chip.Group
          value={status}
          onChange={filtered((value: string | string[]) => setStatus(value as StatusFilter))}
        >
          <Group gap={6}>
            {(Object.keys(STATUS_FILTERS) as StatusFilter[]).map((value) => (
              <Chip key={value} value={value} size="sm">
                {t(`messageLog.statuses.${value}`)}
              </Chip>
            ))}
          </Group>
        </Chip.Group>
      </Group>
      <Group gap="sm" wrap="wrap">
        <Select
          aria-label={t('messageLog.kind')}
          placeholder={t('messageLog.allKinds')}
          clearable
          w={180}
          value={kind}
          onChange={filtered((value: string | null) =>
            setKind(value as MessagingMessagesListKindItem | null),
          )}
          data={KINDS.map((value) => ({ value, label: t(`visitMessages.kinds.${value}`) }))}
        />
        <Select
          aria-label={t('messageLog.channel')}
          placeholder={t('messageLog.allChannels')}
          clearable
          w={150}
          value={channel}
          onChange={filtered((value: string | null) =>
            setChannel(value as MessagingMessagesListChannel | null),
          )}
          data={(['sms', 'email'] as const).map((value) => ({
            value,
            label: t(`messaging.channels.${value}`),
          }))}
        />
        <TextInput
          aria-label={t('messageLog.search')}
          placeholder={t('messageLog.search')}
          leftSection={<IconSearch size={16} />}
          w={260}
          ml="auto"
          value={search}
          onChange={(event) => {
            setSearch(event.currentTarget.value)
            setPage(1)
          }}
        />
      </Group>
      {messages.isError && <Alert color="red">{t('messageLog.loadFailed')}</Alert>}
      {!messages.data && !messages.isError && <Skeleton h={240} />}
      {messages.data && (
        <Paper withBorder radius="md">
          <Box>
            <Table verticalSpacing="sm" highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th w={{ base: 90, sm: 130 }}>{t('messageLog.columns.when')}</Table.Th>
                  <Table.Th w={{ lg: 170 }}>{t('messageLog.columns.client')}</Table.Th>
                  <Table.Th w={140} visibleFrom="sm">
                    {t('messageLog.columns.kind')}
                  </Table.Th>
                  <Table.Th w={70} visibleFrom="sm">
                    {t('messageLog.columns.channel')}
                  </Table.Th>
                  <Table.Th visibleFrom="lg">{t('messageLog.columns.text')}</Table.Th>
                  <Table.Th w={{ base: 120, sm: 150 }}>{t('messageLog.columns.status')}</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {messages.data.results.map((row) => (
                  <Fragment key={row.id}>
                    <LogRow
                      row={row}
                      opened={open === row.id}
                      onToggle={() => setOpen(open === row.id ? null : row.id)}
                    />
                    {open === row.id && <RowDetails row={row} />}
                  </Fragment>
                ))}
                {messages.data.results.length === 0 && (
                  <Table.Tr>
                    <Table.Td colSpan={6}>
                      <Text ta="center" c="dimmed" py="md">
                        {t('messageLog.empty')}
                      </Text>
                    </Table.Td>
                  </Table.Tr>
                )}
              </Table.Tbody>
            </Table>
          </Box>
        </Paper>
      )}
      {messages.data && messages.data.count > PAGE_SIZE && (
        <Group justify="center">
          <Pagination
            total={Math.ceil(messages.data.count / PAGE_SIZE)}
            value={page}
            onChange={setPage}
            size="sm"
            getControlProps={(control) => ({
              'aria-label': t(`clients.pageControls.${control}`),
            })}
          />
        </Group>
      )}
    </Stack>
  )
}

function SummaryCards({ summary, loading }: { summary?: MessagingSummary; loading: boolean }) {
  const { t } = useTranslation()
  if (loading) return <Skeleton h={88} />
  if (!summary) return null
  const balance =
    summary.sms_mode === 'test'
      ? { value: t('messageLog.cards.testMode'), detail: t('messageLog.cards.testModeHint') }
      : summary.balance === null
        ? { value: '–', detail: t('messageLog.cards.noBalance') }
        : {
            value: t('messageLog.cards.balanceSms', { count: summary.balance_sms ?? 0 }),
            detail: t('messageLog.cards.balance', { amount: formatMoney(summary.balance) }),
          }
  const cards: { label: string; value: string; detail: string; color?: string }[] = [
    {
      label: t('messageLog.cards.sms'),
      value: formatNumber(summary.sms),
      detail: t('messageLog.cards.smsDetail', {
        count: summary.sms_parts,
        cost: formatMoney(summary.sms_cost),
      }),
    },
    {
      label: t('messageLog.cards.emails'),
      value: formatNumber(summary.emails),
      detail: t('messageLog.cards.emailsDetail'),
    },
    {
      label: t('messageLog.cards.balanceLabel'),
      ...balance,
      color: summary.balance_low ? 'orange.8' : summary.balance === null ? undefined : 'green.8',
    },
    {
      label: t('messageLog.cards.attention'),
      value: formatNumber(summary.failed_today),
      detail: t('messageLog.cards.attentionDetail'),
      color: summary.failed_today > 0 ? 'red.7' : undefined,
    },
  ]
  return (
    <SimpleGrid cols={{ base: 1, xs: 2, md: 4 }} spacing="sm">
      {cards.map((card) => (
        <Paper key={card.label} withBorder radius="md" px="md" py="sm">
          <Text size="xs" c="dimmed">
            {card.label}
          </Text>
          <Text fz={22} fw={700} mt={4} c={card.color}>
            {card.value}
          </Text>
          <Text size="xs" c="dimmed" mt={2}>
            {card.detail}
          </Text>
        </Paper>
      ))}
    </SimpleGrid>
  )
}

type RowProps = { row: LogMessage; opened: boolean; onToggle: () => void }

function LogRow({ row, opened, onToggle }: RowProps) {
  const { t } = useTranslation()
  const moment = dayjs(row.at)
  const day = nearDay(moment, dayjs())
  return (
    <Table.Tr
      onClick={onToggle}
      style={{ cursor: 'pointer' }}
      bg={opened ? 'var(--mantine-color-teal-0)' : undefined}
      aria-expanded={opened}
    >
      <Table.Td>
        {day ? `${t(`messageLog.days.${day}`)} ${moment.format('H:mm')}` : messageTime(moment)}
      </Table.Td>
      <Table.Td>
        <Text size="sm" fw={600}>
          {row.client ? clientName(row.client) : formatPhone(row.recipient) || '–'}
        </Text>
        {/* A phone has no room for these columns. */}
        <Text size="xs" c="dimmed" hiddenFrom="sm">
          {t(`visitMessages.kinds.${row.kind}`)} · {t(`messaging.channels.${row.channel}`)}
        </Text>
      </Table.Td>
      <Table.Td visibleFrom="sm">{t(`visitMessages.kinds.${row.kind}`)}</Table.Td>
      <Table.Td visibleFrom="sm">{t(`messaging.channels.${row.channel}`)}</Table.Td>
      {/* A tap on the row shows the whole text. */}
      <Table.Td maw={0} visibleFrom="lg">
        <Text size="sm" c="dimmed" truncate="end">
          {row.text || '–'}
        </Text>
      </Table.Td>
      <Table.Td>
        <Group gap={6} wrap="nowrap">
          <Badge circle size="xs" color={MESSAGE_COLORS[row.status]} />
          <Text size="sm">{t(`visitMessages.statuses.${row.status}`)}</Text>
        </Group>
      </Table.Td>
    </Table.Tr>
  )
}

function RowDetails({ row }: { row: LogMessage }) {
  const { t } = useTranslation()
  const labels = useMessageLabels()
  const queryClient = useQueryClient()
  const [error, setError] = useState<string>()
  const inline = { mutation: { meta: { errorHandledInline: true } } }
  const cancel = useMessagingMessagesCancelCreate(inline)
  const resend = useMessagingMessagesResendCreate(inline)
  const pending = cancel.isPending || resend.isPending
  const went = row.status === 'sent' || row.status === 'delivered'
  const facts = [
    labels.detail(row),
    row.recipient && (row.channel === 'sms' ? formatPhone(row.recipient) : row.recipient),
    went && row.parts ? t('messageLog.parts', { count: row.parts }) : '',
    row.sent_by && t('messageLog.sentBy', { name: row.sent_by }),
    row.consent_overridden ? t('messageLog.withoutConsent') : '',
  ].filter(Boolean)

  const run = (action: RowAction) => {
    setError(undefined)
    const mutation = action === 'cancel' ? cancel : resend
    mutation.mutate(
      { id: row.id },
      {
        onSuccess: (result) => {
          void queryClient.invalidateQueries({
            predicate: (query) => String(query.queryKey[0]).startsWith('/api/messaging/'),
          })
          notifications.show({
            color: result.status === 'sent' || result.status === 'cancelled' ? 'green' : 'orange',
            message:
              action === 'cancel'
                ? t('messageLog.cancelled')
                : result.status === 'sent'
                  ? t('messageLog.sent')
                  : t('messageLog.notSent', {
                      status: t(`visitMessages.statuses.${result.status}`),
                      reason: result.error,
                    }),
          })
        },
        onError: (problem) => {
          const found = apiErrorMessages(problem)
          setError(found.message ?? Object.values(found.fields)[0] ?? t('errors.generic'))
        },
      },
    )
  }

  return (
    <Table.Tr bg="var(--mantine-color-teal-0)">
      <Table.Td colSpan={6} pt={0}>
        <Stack gap={8} pl={{ base: 0, md: 300 }} pb={6}>
          {row.subject && (
            <Text size="sm" fw={600}>
              {row.subject}
            </Text>
          )}
          {row.text && (
            <Paper bg="gray.0" radius="md" px="sm" py={8}>
              <Text size="sm" style={{ whiteSpace: 'pre-line' }}>
                {row.text}
              </Text>
            </Paper>
          )}
          <Text size="xs" c={row.status === 'failed' ? 'red.7' : 'dimmed'}>
            {facts.join(' · ')}
          </Text>
          {error && <Alert color="red">{error}</Alert>}
          <Group gap="xs">
            {rowActions(row.status, row.kind).map((action) => (
              <Button
                key={action}
                size="compact-sm"
                variant={action === 'cancel' ? 'default' : 'filled'}
                disabled={pending}
                loading={action === 'cancel' ? cancel.isPending : resend.isPending}
                onClick={() => run(action)}
              >
                {t(`messageLog.actions.${action}`)}
              </Button>
            ))}
            {row.booking !== null && row.visit_at && (
              <Anchor component={Link} size="sm" to={visitPath(row.booking, row.visit_at)}>
                {t('messageLog.openVisit')}
              </Anchor>
            )}
          </Group>
        </Stack>
      </Table.Td>
    </Table.Tr>
  )
}
