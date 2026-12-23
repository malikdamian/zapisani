import {
  Alert,
  Anchor,
  Badge,
  Button,
  Group,
  Paper,
  Skeleton,
  Stack,
  Table,
  Text,
} from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'

import { useClientsList } from '../../../api/generated/clients/clients'
import { useMessagingCampaignsList } from '../../../api/generated/messaging/messaging'
import type { Campaign } from '../../../api/generated/model'
import { MainAction } from '../../../components/MainAction'
import { formatHour, formatMoney, formatNumber, formatWeekdayDate } from '../../../lib/format'
import { campaignState, STATE_COLORS } from './campaigns'
import { useNewCampaign } from './queries'
import { useAudienceText } from './useAudienceText'

/** SMS i e-mail > Promocje (docs/mockups/step7/Promocje.dc.html). */
export function CampaignsPage() {
  const { t } = useTranslation()
  const campaigns = useMessagingCampaignsList()
  const create = useNewCampaign()

  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Text size="sm" c="dimmed">
          {t('campaigns.intro')}
        </Text>
        <MainAction loading={create.isPending} onClick={() => create.open()}>
          {t('campaigns.add')}
        </MainAction>
      </Group>
      <ConsentCard />
      {campaigns.isError && <Alert color="red">{t('campaigns.loadFailed')}</Alert>}
      {campaigns.isPending && <Skeleton h={240} />}
      {campaigns.data?.length === 0 && (
        <Paper withBorder radius="md" p="xl">
          <Stack gap={4} align="center">
            <Text fw={600}>{t('campaigns.empty.title')}</Text>
            <Text size="sm" c="dimmed" ta="center" maw={520}>
              {t('campaigns.empty.text')}
            </Text>
          </Stack>
        </Paper>
      )}
      {campaigns.data && campaigns.data.length > 0 && <CampaignTable campaigns={campaigns.data} />}
    </Stack>
  )
}

/** How many clients can get a promotion at all, and the way to those to ask (CMP-5). */
function ConsentCard() {
  const { t } = useTranslation()
  const all = useClientsList({ is_archived: false, page_size: 1 })
  const agreed = useClientsList({ is_archived: false, sms_marketing: true, page_size: 1 })
  if (!all.data || !agreed.data) return null
  return (
    <Paper withBorder radius="md" px="md" py="sm">
      <Group justify="space-between" gap="sm">
        <div style={{ flex: '1 1 320px' }}>
          <Text fw={600}>
            {t('campaigns.consents.title', {
              agreed: formatNumber(agreed.data.count),
              total: formatNumber(all.data.count),
            })}
          </Text>
          <Text size="sm" c="dimmed">
            {t('campaigns.consents.hint')}
          </Text>
        </div>
        <Button component={Link} to="/clients?noSmsMarketing=1" variant="default">
          {t('campaigns.consents.show')}
        </Button>
      </Group>
    </Paper>
  )
}

function CampaignTable({ campaigns }: { campaigns: Campaign[] }) {
  const { t } = useTranslation()
  return (
    <Paper withBorder radius="md">
      <Table verticalSpacing="sm" horizontalSpacing="md" highlightOnHover>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>{t('campaigns.columns.name')}</Table.Th>
            <Table.Th>{t('campaigns.columns.when')}</Table.Th>
            <Table.Th visibleFrom="sm">{t('campaigns.columns.clients')}</Table.Th>
            <Table.Th visibleFrom="sm">{t('campaigns.columns.delivered')}</Table.Th>
            <Table.Th visibleFrom="md">{t('campaigns.columns.booked')}</Table.Th>
            <Table.Th visibleFrom="sm" ta="right">
              {t('campaigns.columns.cost')}
            </Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {campaigns.map((campaign) => (
            <CampaignRow key={campaign.id} campaign={campaign} />
          ))}
        </Table.Tbody>
      </Table>
    </Paper>
  )
}

function CampaignRow({ campaign }: { campaign: Campaign }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const audienceText = useAudienceText()
  const state = campaignState(campaign)
  const results = campaign.results
  const moment =
    state === 'draft' ? campaign.updated_at : (campaign.send_at ?? campaign.confirmed_at)
  const time = moment ? `${formatWeekdayDate(moment)}, ${formatHour(moment)}` : ''
  const path = `/messages/campaigns/${campaign.id}`
  const started = results !== null && results.sent > 0

  return (
    <Table.Tr style={{ cursor: 'pointer' }} onClick={() => void navigate(path)}>
      <Table.Td>
        <Anchor
          component={Link}
          to={path}
          fw={600}
          size="sm"
          c="var(--mantine-color-text)"
          onClick={(event) => event.stopPropagation()}
        >
          {campaign.name}
        </Anchor>
        <Text size="sm" c="dimmed">
          {audienceText(campaign)}
        </Text>
      </Table.Td>
      <Table.Td>
        <Badge variant="light" color={STATE_COLORS[state]} tt="none">
          {t(`campaigns.states.${state}`)}
        </Badge>
        <Text size="sm" c="dimmed" mt={2}>
          {state === 'draft' ? t('campaigns.changedAt', { time }) : time}
        </Text>
      </Table.Td>
      <Table.Td visibleFrom="sm">
        {!results
          ? '–'
          : state === 'stopped'
            ? t('campaigns.sentOf', { sent: results.sent, all: results.recipients })
            : formatNumber(results.recipients)}
      </Table.Td>
      <Table.Td visibleFrom="sm">{started ? formatNumber(results.delivered) : '–'}</Table.Td>
      <Table.Td visibleFrom="md">{started ? formatNumber(results.booked) : '–'}</Table.Td>
      <Table.Td visibleFrom="sm" ta="right" fw={600}>
        {!results
          ? '–'
          : state === 'planned'
            ? t('campaigns.about', { cost: formatMoney(results.estimated_cost) })
            : formatMoney(results.cost)}
      </Table.Td>
    </Table.Tr>
  )
}
