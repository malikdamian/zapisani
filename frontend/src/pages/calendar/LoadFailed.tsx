import { Alert, Button, Group } from '@mantine/core'
import { useTranslation } from 'react-i18next'

/** The calendar did not load, on the grid and on the phone. */
export function LoadFailed({ onRetry }: { onRetry: () => void }) {
  const { t } = useTranslation()
  return (
    <Alert color="red">
      <Group justify="space-between">
        {t('calendar.loadFailed')}
        <Button variant="white" color="red" size="xs" onClick={onRetry}>
          {t('common.retry')}
        </Button>
      </Group>
    </Alert>
  )
}
