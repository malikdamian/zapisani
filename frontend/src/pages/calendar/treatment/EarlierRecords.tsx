import { Paper, Stack, Text, Title } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { TreatmentRecord } from '../../../api/generated/model'
import { formatDate } from '../../../lib/format'
import { settingsLine } from './record'

/** The client's earlier records, the one to start from on top. */
export function EarlierRecords({ records }: { records: readonly TreatmentRecord[] }) {
  const { t } = useTranslation()
  return (
    <Paper withBorder radius="md" p="md" w={{ base: '100%', md: 340 }}>
      <Title order={2} size="h5">
        {t('treatment.earlier')}
      </Title>
      {records.length === 0 && (
        <Text size="sm" c="dimmed" mt="xs">
          {t('treatment.noEarlier')}
        </Text>
      )}
      <Stack gap="sm" mt="sm">
        {records.map((record) => (
          <Stack
            key={record.id}
            gap={2}
            pt="sm"
            style={{ borderTop: '1px solid var(--mantine-color-gray-2)' }}
          >
            <Text size="sm">
              <strong>{formatDate(record.starts_at)}</strong>{' '}
              <Text span size="sm" c="dimmed">
                {record.person}
              </Text>
            </Text>
            <Text size="sm">
              {[record.values.find(({ match }) => match)?.value ?? record.service]
                .concat(settingsLine(record) || [])
                .join(': ')}
            </Text>
            {record.products && <Text size="sm">{record.products}</Text>}
            {record.reaction && (
              <Text size="sm" c="dimmed">
                {t(`treatment.reactions.${record.reaction}`)}
              </Text>
            )}
            {record.notes && (
              <Text size="sm" c="dimmed" style={{ whiteSpace: 'pre-line' }}>
                {record.notes}
              </Text>
            )}
          </Stack>
        ))}
      </Stack>
    </Paper>
  )
}
