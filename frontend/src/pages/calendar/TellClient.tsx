import { Alert, Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { AdviceToTell } from '../../api/generated/model'
import { useCareTitle } from '../messages/care/useCareTitle'

type Props = {
  advice: readonly Pick<AdviceToTell, 'care_message' | 'moment' | 'days' | 'text' | 'problem'>[]
}

/** The advice that no message will bring: staff say it, e.g. on the phone while booking. */
export function TellClient({ advice }: Props) {
  const { t } = useTranslation()
  const title = useCareTitle()
  if (advice.length === 0) return null
  return (
    <Alert color="orange" title={t('visitCare.tellTitle')}>
      <Stack gap="xs">
        {advice.map((entry) => (
          <div key={entry.care_message}>
            <Text size="sm">{entry.text}</Text>
            <Text size="xs" c="dimmed">
              {t('visitCare.wontGo', { title: title(entry), problem: entry.problem })}
            </Text>
          </div>
        ))}
      </Stack>
    </Alert>
  )
}
