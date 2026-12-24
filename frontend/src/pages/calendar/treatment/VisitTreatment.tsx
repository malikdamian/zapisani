import { Alert, Button, Stack, Text } from '@mantine/core'
import { IconBulb, IconClipboardText } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import type { Booking } from '../../../api/generated/model'
import { useTreatmentRecordsVisitList } from '../../../api/generated/treatment-records/treatment-records'
import { formatDate } from '../../../lib/format'
import { mayRecord, treatmentPath } from './record'

/** In the visit panel: what to remember from the last treatment, and the way to the record. For
 * people with `treatment_records`. */
export function VisitTreatment({ booking }: { booking: Booking }) {
  const { t } = useTranslation()
  const rows = useTreatmentRecordsVisitList(
    { booking: booking.id },
    { query: { meta: { errorHandledInline: true } } },
  )
  if (rows.isError) {
    return (
      <Text size="sm" c="red">
        {t('treatment.loadFailed')}
      </Text>
    )
  }
  const hints = (rows.data ?? []).flatMap((row) => {
    const last = row.earlier.find((record) => record.id === row.last)
    return last?.next_time ? [{ row, last }] : []
  })
  const saved = rows.data?.some((row) => row.record) ?? false

  return (
    <Stack gap="xs">
      {hints.map(({ row, last }) => (
        <Alert key={row.item} color="blue" variant="light" icon={<IconBulb size={16} />}>
          <Text size="sm">
            <strong>
              {t('treatment.forToday', { day: formatDate(last.starts_at) })}
              {(rows.data?.length ?? 0) > 1 && ` (${row.service})`}:
            </strong>{' '}
            {last.next_time}
          </Text>
        </Alert>
      ))}
      {(saved || mayRecord(booking)) && (
        <Button
          component={Link}
          to={treatmentPath(booking.id)}
          variant="default"
          leftSection={<IconClipboardText size={16} />}
        >
          {t(saved ? 'treatment.open' : 'treatment.add')}
        </Button>
      )}
    </Stack>
  )
}
