import { Alert, Button, Group, Modal, Stack, Text } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError, apiErrorMessages } from '../../../api/client'
import {
  getMessagingCampaignsRecipientsListQueryKey,
  useMessagingCampaignsConfirmCreate,
} from '../../../api/generated/messaging/messaging'
import type { CampaignPreview } from '../../../api/generated/model'
import { formatHour, formatMoney, formatWeekdayDate } from '../../../lib/format'
import { PREVIEW_KEY, useKeepCampaign, useNotifySaved } from './queries'

type Props = {
  campaignId: number
  preview: CampaignPreview
  /** Empty: right away. */
  sendAt: string | null
  onClose: () => void
}

/** The last question before sending, with the numbers the person agrees to. */
export function ConfirmCampaignModal({ campaignId, preview, sendAt, onClose }: Props) {
  const { t } = useTranslation()
  const keep = useKeepCampaign()
  const notify = useNotifySaved()
  const queryClient = useQueryClient()
  // The newer numbers from the server, when the recipients changed meanwhile.
  const [changed, setChanged] = useState<{ before: number; now: CampaignPreview } | null>(null)
  const numbers = changed?.now ?? preview
  const count = numbers.receiving
  const confirm = useMessagingCampaignsConfirmCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (campaign) => {
        notify(t(sendAt ? 'campaigns.confirm.planned' : 'campaigns.confirm.started'))
        onClose()
        keep(campaign)
      },
      onError: (error) => {
        if (error instanceof ApiError && error.status === 409) {
          setChanged({ before: count, now: error.data as CampaignPreview })
          // The editor behind shows the same numbers after "Wróć do edycji".
          void queryClient.invalidateQueries({ queryKey: [PREVIEW_KEY] })
          void queryClient.invalidateQueries({
            queryKey: getMessagingCampaignsRecipientsListQueryKey(campaignId),
          })
        }
      },
    },
  })
  const messages = apiErrorMessages(confirm.error)
  const problem =
    confirm.error && confirm.error.status !== 409
      ? (messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'))
      : undefined
  const when = sendAt ? `${formatWeekdayDate(sendAt)} o ${formatHour(sendAt)}` : ''

  return (
    <Modal
      opened
      onClose={onClose}
      title={t(sendAt ? 'campaigns.confirm.titleLater' : 'campaigns.confirm.titleNow')}
    >
      <Stack>
        {changed && !problem && (
          <Alert color="orange">
            {t('campaigns.confirm.changed', { before: changed.before, now: count })}
          </Alert>
        )}
        <Text size="sm">
          {t(sendAt ? 'campaigns.confirm.textLater' : 'campaigns.confirm.textNow', {
            count,
            when,
            cost: formatMoney(numbers.cost),
          })}
        </Text>
        {problem && <Alert color="red">{problem}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('campaigns.confirm.back')}
          </Button>
          <Button
            loading={confirm.isPending}
            disabled={count === 0}
            onClick={() => confirm.mutate({ id: campaignId, data: { recipients: count } })}
          >
            {t(sendAt ? 'campaigns.confirm.plan' : 'campaigns.confirm.send', { count })}
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}
