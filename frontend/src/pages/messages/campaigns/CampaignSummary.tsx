import {
  Alert,
  Anchor,
  Badge,
  Button,
  Group,
  Modal,
  Paper,
  SimpleGrid,
  Stack,
  Text,
  Title,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { IconChevronLeft } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import {
  useMessagingCampaignsMessagesList,
  useMessagingCampaignsStopCreate,
} from '../../../api/generated/messaging/messaging'
import type { Campaign } from '../../../api/generated/model'
import {
  formatHour,
  formatMoney,
  formatNumber,
  formatPercent,
  formatWeekdayDate,
} from '../../../lib/format'
import { CampaignMessages } from './CampaignMessages'
import { bookedShare, campaignState, FIRST_MESSAGES, STATE_COLORS } from './campaigns'
import { useKeepCampaign, useNewCampaign, useNotifySaved } from './queries'
import { useAudienceText } from './useAudienceText'

/** A confirmed promotion: what went, what it cost, and "Zatrzymaj" for what has not gone. */
export function CampaignSummary({ campaign }: { campaign: Campaign }) {
  const { t } = useTranslation()
  const audienceText = useAudienceText()
  const state = campaignState(campaign)
  const results = campaign.results
  const moment = campaign.send_at ?? campaign.confirmed_at
  const create = useNewCampaign()
  // The page of the list that opens first, so nothing more is asked for.
  const sample = useMessagingCampaignsMessagesList(campaign.id, FIRST_MESSAGES).data?.results[0]
  if (!results) return null

  const cards = [
    {
      label: t('campaigns.results.delivered'),
      value: formatNumber(results.delivered),
      detail: t('campaigns.results.ofSent', { count: results.sent }),
    },
    {
      label: t('campaigns.columns.booked'),
      value: formatNumber(results.booked),
      detail: results.sent
        ? t('campaigns.results.bookedShare', {
            percent: formatPercent(bookedShare(results)),
          })
        : t('campaigns.results.nothingSent'),
    },
    {
      label: t('campaigns.results.cost'),
      value: formatMoney(results.cost),
      detail: t('campaigns.results.parts', { count: results.parts }),
    },
    {
      label: t('campaigns.results.failed'),
      value: formatNumber(results.failed),
      detail: t('campaigns.results.skipped', { count: results.skipped }),
    },
  ]

  return (
    <Stack gap="md">
      <Group gap="sm">
        <BackLink />
        <Title order={2} size="h4">
          {campaign.name}
        </Title>
        <Badge variant="light" color={STATE_COLORS[state]} tt="none">
          {t(`campaigns.states.${state}`)}
        </Badge>
        {moment && (
          <Text size="sm" c="dimmed">
            {t('campaigns.results.confirmedBy', {
              time: `${formatWeekdayDate(moment)}, ${formatHour(moment)}`,
              name: campaign.confirmed_by_name,
            })}
          </Text>
        )}
        <Group ml="auto" gap="sm">
          <Button
            variant="default"
            loading={create.isPending}
            onClick={() => create.copy(campaign)}
          >
            {t('campaigns.results.copy')}
          </Button>
          {results.waiting > 0 && <StopButton campaign={campaign} />}
        </Group>
      </Group>
      {results.waiting > 0 && (
        <Alert color="blue">
          {t('campaigns.results.waiting', {
            waiting: formatNumber(results.waiting),
            all: formatNumber(results.recipients),
          })}
        </Alert>
      )}
      <SimpleGrid cols={{ base: 2, md: 4 }} spacing="sm">
        {cards.map((card) => (
          <Paper key={card.label} withBorder radius="md" px="md" py="sm">
            <Text size="sm" c="dimmed">
              {card.label}
            </Text>
            <Text fz={22} fw={700}>
              {card.value}
            </Text>
            <Text size="sm" c="dimmed">
              {card.detail}
            </Text>
          </Paper>
        ))}
      </SimpleGrid>
      <Text size="sm" c="dimmed">
        {t('campaigns.results.notProof')}
      </Text>
      <Group align="flex-start" gap="lg">
        <CampaignMessages campaign={campaign} />
        <Paper withBorder radius="md" p="md" w={{ base: '100%', md: 300 }}>
          <Stack gap="xs">
            <Text size="sm" c="dimmed">
              {t('campaigns.results.text')}
            </Text>
            <SmsBubble text={sample?.text ?? campaign.text ?? ''} />
            <Text size="sm" c="dimmed">
              {t('campaigns.results.audience', { audience: audienceText(campaign) })}
            </Text>
          </Stack>
        </Paper>
      </Group>
    </Stack>
  )
}

export function BackLink() {
  const { t } = useTranslation()
  return (
    <Anchor component={Link} to="/messages/campaigns" fw={600} size="sm">
      <Group gap={4} wrap="nowrap">
        <IconChevronLeft size={14} />
        {t('campaigns.title')}
      </Group>
    </Anchor>
  )
}

export function SmsBubble({ text }: { text: string }) {
  return (
    <Paper
      bg="gray.2"
      px="sm"
      py="xs"
      style={{
        borderRadius: '16px 16px 16px 4px',
        whiteSpace: 'pre-wrap',
        wordBreak: 'break-word',
      }}
    >
      <Text size="sm">{text}</Text>
    </Paper>
  )
}

function StopButton({ campaign }: { campaign: Campaign }) {
  const { t } = useTranslation()
  const [opened, dialog] = useDisclosure()
  const keep = useKeepCampaign()
  const notify = useNotifySaved()
  const stop = useMessagingCampaignsStopCreate({
    mutation: {
      onSuccess: (stopped) => {
        keep(stopped)
        notify(t('campaigns.stop.done'))
      },
      onSettled: dialog.close,
    },
  })
  return (
    <>
      <Button variant="default" color="red" onClick={dialog.open}>
        {t('campaigns.stop.button')}
      </Button>
      <Modal opened={opened} onClose={dialog.close} title={t('campaigns.stop.title')}>
        <Stack>
          <Text size="sm">
            {t('campaigns.stop.text', { count: campaign.results?.waiting ?? 0 })}
          </Text>
          <Group justify="flex-end">
            <Button variant="default" onClick={dialog.close}>
              {t('common.cancel')}
            </Button>
            <Button
              color="red"
              loading={stop.isPending}
              onClick={() => stop.mutate({ id: campaign.id })}
            >
              {t('campaigns.stop.button')}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  )
}
