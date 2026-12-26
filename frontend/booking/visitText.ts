import dayjs from 'dayjs'
import { useTranslation } from 'react-i18next'

import {
  formatDayHeading,
  formatHour,
  formatLongDuration,
  formatPrice,
  isoDay,
  today,
} from '../src/lib/format'
import type { OnlineVisit } from './api/generated/model'

/** A booked visit in words. */
export function useVisitText() {
  const { t } = useTranslation()
  return (visit: OnlineVisit) => {
    const price = formatPrice(visit.price)
    const minutes = dayjs(visit.ends_at).diff(visit.starts_at, 'minute')
    const when = t('summary.when', {
      day: formatDayHeading(isoDay(visit.starts_at), today()),
      time: formatHour(visit.starts_at),
    })
    return {
      when,
      /** Inside a sentence. */
      whenInText: when.charAt(0).toLocaleLowerCase('pl') + when.slice(1),
      names: visit.services.map((service) => service.name).join(' + '),
      details: [
        ...visit.people,
        formatLongDuration(minutes),
        visit.price_max ? t('summary.from', { price }) : price,
      ],
    }
  }
}
