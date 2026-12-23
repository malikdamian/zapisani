import { Alert, Skeleton } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { useParams } from 'react-router'

import { useMessagingCampaignsRetrieve } from '../../../api/generated/messaging/messaging'
import { CampaignEditor } from './CampaignEditor'
import { CampaignSummary } from './CampaignSummary'

/** A promotion: a draft opens in the editor, a confirmed one with what came of it. */
export function CampaignPage() {
  const { t } = useTranslation()
  const { campaignId } = useParams()
  const id = Number(campaignId)
  const campaign = useMessagingCampaignsRetrieve(id, {
    query: {
      meta: { errorHandledInline: true },
      // The numbers grow while the messages go.
      refetchInterval: ({ state }) => (state.data?.results?.waiting ? 30_000 : false),
    },
  })

  if (campaign.isError) return <Alert color="red">{t('campaigns.notFound')}</Alert>
  // The editor starts from the draft once, so it waits for the current one.
  if (!campaign.data || !campaign.isFetchedAfterMount) return <Skeleton h={520} />
  if (campaign.data.status === 'draft') return <CampaignEditor key={id} campaign={campaign.data} />
  return <CampaignSummary campaign={campaign.data} />
}
