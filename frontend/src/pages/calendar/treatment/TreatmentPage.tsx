import { Alert, Anchor, Button, Group, Skeleton, Stack, Tabs, Text, Title } from '@mantine/core'
import { IconArrowLeft } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { Link, useParams, useSearchParams } from 'react-router'

import { useBookingsRetrieve } from '../../../api/generated/bookings/bookings'
import { useTreatmentRecordsVisitList } from '../../../api/generated/treatment-records/treatment-records'
import dayjs from 'dayjs'
import { APP_TIME_ZONE } from '../../../lib/format'
import { clientName } from '../../clients/clients'
import { FormStateBadge } from '../forms/FormStateBadge'
import { visitStart, visitWhen } from '../visitActions'
import { mayRecord } from './record'
import { RecordEditor } from './RecordEditor'

/** "Zapis zabiegu" of a visit (docs/mockups/step10/ZapisZabiegu.dc.html). */
export function TreatmentPage() {
  const { t } = useTranslation()
  const { bookingId } = useParams()
  const id = Number(bookingId)
  const [params, setParams] = useSearchParams()
  const query = { meta: { errorHandledInline: true } }
  const visit = useBookingsRetrieve(id, { query })
  const rows = useTreatmentRecordsVisitList({ booking: id }, { query })

  if (visit.isError || rows.isError) {
    return (
      <Alert color="red">
        <Group justify="space-between">
          {t('treatment.loadFailed')}
          <Button
            variant="white"
            color="red"
            size="xs"
            onClick={() => {
              void visit.refetch()
              void rows.refetch()
            }}
          >
            {t('common.retry')}
          </Button>
        </Group>
      </Alert>
    )
  }
  if (!visit.data || !rows.data) return <Skeleton h={480} />

  const booking = visit.data
  const name = clientName(booking.client_info)
  const start = visitStart(booking)
  const day = start && dayjs(start).tz(APP_TIME_ZONE).format('YYYY-MM-DD')
  const selected = rows.data.find((row) => String(row.item) === params.get('item')) ?? rows.data[0]

  return (
    <Stack>
      <div>
        <Anchor
          component={Link}
          to={day ? `/calendar?date=${day}&visit=${booking.id}` : '/calendar'}
          size="sm"
        >
          <Group gap={4} component="span" display="inline-flex">
            <IconArrowLeft size={14} />
            {t('treatment.back')}
          </Group>
        </Anchor>
        <Title order={1} size="h2">
          {t('treatment.title')}
        </Title>
        <Text c="dimmed">
          {[name, visitWhen(booking), rows.data.length === 1 && selected.service]
            .filter(Boolean)
            .join(' · ')}
        </Text>
        {booking.form_state && (
          <Group gap="xs" mt={4}>
            <Text size="sm">{t('visitForms.title')}:</Text>
            <FormStateBadge state={booking.form_state} />
          </Group>
        )}
      </div>
      {rows.data.length > 1 && (
        <Tabs
          value={String(selected.item)}
          onChange={(item) => item && setParams({ item }, { replace: true })}
        >
          <Tabs.List>
            {rows.data.map((row) => (
              <Tabs.Tab key={row.item} value={String(row.item)}>
                {row.service}
              </Tabs.Tab>
            ))}
          </Tabs.List>
        </Tabs>
      )}
      {selected && (
        <RecordEditor
          key={selected.item}
          row={selected}
          client={name}
          closed={!mayRecord(booking)}
        />
      )}
    </Stack>
  )
}
