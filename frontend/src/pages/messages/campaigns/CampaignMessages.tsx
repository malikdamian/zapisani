import { Alert, Anchor, Chip, Group, Pagination, Paper, Skeleton, Stack, Text } from '@mantine/core'
import { keepPreviousData } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { useMessagingCampaignsMessagesList } from '../../../api/generated/messaging/messaging'
import type {
  Campaign,
  CampaignMessage,
  MessagingCampaignsMessagesListShow,
} from '../../../api/generated/model'
import { formatPhone, formatWeekdayDate } from '../../../lib/format'
import { clientName } from '../../clients/clients'
import { MESSAGE_COLORS } from '../messageLabels'
import { FIRST_MESSAGES, MESSAGES_PAGE } from './campaigns'

const SHOWN = ['all', 'booked', 'failed'] as const
type Shown = (typeof SHOWN)[number]

/** Each client of a promotion: what happened to her SMS and the visit she made after it. */
export function CampaignMessages({ campaign }: { campaign: Campaign }) {
  const { t } = useTranslation()
  const [shown, setShown] = useState<Shown>('all')
  const [page, setPage] = useState(1)
  const show: MessagingCampaignsMessagesListShow | undefined = shown === 'all' ? undefined : shown
  const messages = useMessagingCampaignsMessagesList(
    campaign.id,
    { ...FIRST_MESSAGES, page, ...(show ? { show } : {}) },
    {
      query: {
        placeholderData: keepPreviousData,
        refetchInterval: campaign.results?.waiting ? 30_000 : false,
      },
    },
  )
  const results = campaign.results
  const counts = {
    all: results?.recipients ?? 0,
    booked: results?.booked ?? 0,
    failed: results?.failed ?? 0,
  }
  const pages = Math.ceil((messages.data?.count ?? 0) / MESSAGES_PAGE)

  return (
    <Paper withBorder radius="md" style={{ flex: '1 1 480px', minWidth: 0 }}>
      <Chip.Group
        value={shown}
        onChange={(value) => {
          setShown(value as Shown)
          setPage(1)
        }}
      >
        <Group gap={6} p="sm">
          {SHOWN.map((value) => (
            <Chip key={value} value={value}>
              {t(`campaigns.results.show.${value}`, { number: counts[value] })}
            </Chip>
          ))}
        </Group>
      </Chip.Group>
      {messages.isError && (
        <Alert color="red" m="sm">
          {t('campaigns.to.listFailed')}
        </Alert>
      )}
      {messages.isPending && <Skeleton h={160} />}
      {messages.data?.results.length === 0 && (
        <Text size="sm" c="dimmed" p="md">
          {t('campaigns.results.none')}
        </Text>
      )}
      <Stack gap={0}>
        {messages.data?.results.map((message) => (
          <MessageRow key={message.id} message={message} />
        ))}
      </Stack>
      {pages > 1 && (
        <Pagination
          total={pages}
          value={page}
          onChange={setPage}
          size="sm"
          p="sm"
          getControlProps={(control) => ({ 'aria-label': t(`clients.pageControls.${control}`) })}
        />
      )}
    </Paper>
  )
}

function MessageRow({ message }: { message: CampaignMessage }) {
  const { t } = useTranslation()
  const { client, visit, status } = message
  const went = status === 'sent' || status === 'delivered'
  return (
    <Group
      gap="sm"
      px="md"
      py="xs"
      style={{ rowGap: 0, borderTop: '1px solid var(--mantine-color-default-border)' }}
    >
      <Anchor
        component={Link}
        to={`/clients/${client.id}`}
        size="sm"
        fw={600}
        style={{ flex: '1 1 160px' }}
      >
        {clientName(client)}
      </Anchor>
      <Text size="sm" c="dimmed" flex="1 1 110px">
        {message.recipient ? formatPhone(message.recipient) : '–'}
      </Text>
      <Text size="sm" fw={500} c={`${MESSAGE_COLORS[status]}.8`} flex="1 1 110px">
        {t(`visitMessages.statuses.${status}`)}
      </Text>
      <Text size="sm" c={visit ? undefined : 'dimmed'} flex="1 1 220px">
        {visit
          ? t('campaigns.results.visit', {
              day: formatWeekdayDate(visit.starts_at),
              services: visit.services.join(', '),
            })
          : went
            ? t('campaigns.results.noVisit')
            : message.error}
      </Text>
    </Group>
  )
}
