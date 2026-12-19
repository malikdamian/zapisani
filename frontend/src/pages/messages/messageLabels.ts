import dayjs from 'dayjs'
import { useTranslation } from 'react-i18next'

import type { MessageStatusEnum, VisitMessage } from '../../api/generated/model'
import { messageTime } from './messaging'

export const MESSAGE_COLORS: Record<MessageStatusEnum, string> = {
  scheduled: 'blue',
  sending: 'blue',
  sent: 'teal',
  delivered: 'green',
  failed: 'red',
  skipped: 'orange',
  cancelled: 'gray',
}

/** How a message row reads: "Przypomnienie SMS · doręczone", "doręczone pon 21.12 o 9:00". */
export function useMessageLabels() {
  const { t } = useTranslation()
  const when = (moment: string) => messageTime(dayjs(moment))
  return {
    title: (row: VisitMessage): string =>
      `${t(`visitMessages.kinds.${row.kind}`)} ${t(`messaging.channels.${row.channel}`)} · ${t(`visitMessages.statuses.${row.status}`)}`,
    detail: (row: VisitMessage): string => {
      if (row.status === 'scheduled') return t('visitMessages.at', { when: when(row.due_at) })
      if (row.status === 'delivered' && row.delivered_at) {
        return t('visitMessages.deliveredAt', { when: when(row.delivered_at) })
      }
      if ((row.status === 'sent' || row.status === 'delivered') && row.sent_at) {
        return t('visitMessages.sentAt', { when: when(row.sent_at) })
      }
      return row.error || when(row.created_at)
    },
  }
}
