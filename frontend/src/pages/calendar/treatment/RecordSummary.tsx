import { Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { TreatmentRecord } from '../../../api/generated/model'
import { settingsLine } from './record'

/** What was set, used and seen, without the day and the person. */
export function RecordSummary({ record }: { record: TreatmentRecord }) {
  const { t } = useTranslation()
  return (
    <>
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
    </>
  )
}
