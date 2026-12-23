import { Skeleton, Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import { useBookingsPreviousTreatmentsList } from '../../api/generated/bookings/bookings'
import { formatDate } from '../../lib/format'

/** What the client had done before, for a person who cannot open the client card (UXR-4). */
export function PreviousTreatments({ booking }: { booking: number }) {
  const { t } = useTranslation()
  const treatments = useBookingsPreviousTreatmentsList(booking, {
    query: { meta: { errorHandledInline: true } },
  })
  return (
    <div>
      <Text size="xs" c="dimmed">
        {t('visitPanel.treatments.title')}
      </Text>
      {treatments.isError ? (
        <Text size="sm" c="red">
          {t('visitPanel.treatments.loadFailed')}
        </Text>
      ) : !treatments.data ? (
        <Skeleton h={20} />
      ) : treatments.data.length === 0 ? (
        <Text size="sm">{t('visitPanel.treatments.empty')}</Text>
      ) : (
        <Stack gap={2}>
          {treatments.data.map((visit, index) => (
            <Text key={index} size="sm">
              {formatDate(visit.starts_at)} · {visit.services.join(', ')}
            </Text>
          ))}
        </Stack>
      )}
    </div>
  )
}
