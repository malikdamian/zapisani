import {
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

import { useMessagingCampaignsStopCreate } from '../../../api/generated/messaging/messaging'
import type { Campaign } from '../../../api/generated/model'
import { formatHour, formatMoney, formatNumber, formatWeekdayDate } from '../../../lib/format'
import { campaignState, STATE_COLORS } from './campaigns'
import { useKeepCampaign, useNotifySaved } from './queries'
import { useAudienceText } from './useAudienceText'

/** A confirmed promotion: what went, what it cost, and "Zatrzymaj" for what has not gone. */
export function CampaignSummary({ campaign }: { campaign: Campaign }) {
  const { t } = useTranslation()
  const audienceText = useAudienceText()
  const state = campaignState(campaign)
  const results = campaign.results
  const moment = campaign.send_at ?? campaign.confirmed_at
  if (!results) return null

  const cards = [
    {
      label: t('campaigns.results.delivered'),
      value: formatNumber(results.delivered),
      detail: t('campaigns.results.ofSent', { count: results.sent }),
    },
    {
      label: t('campaigns.results.waiting'),
      value: formatNumber(results.waiting),
      detail: t('campaigns.results.ofAll', { count: results.recipients }),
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
        <Group ml="auto">{results.waiting > 0 && <StopButton campaign={campaign} />}</Group>
      </Group>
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
      <Paper withBorder radius="md" p="md" maw={420}>
        <Stack gap="xs">
          <Text size="sm" c="dimmed">
            {t('campaigns.results.text')}
          </Text>
          <SmsBubble text={campaign.text ?? ''} />
          <Text size="sm" c="dimmed">
            {t('campaigns.results.audience', { audience: audienceText(campaign) })}
          </Text>
        </Stack>
      </Paper>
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
