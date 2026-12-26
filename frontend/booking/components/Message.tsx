import { Button, Stack, Text, Title } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/client'

type Props = { title: string; text: string; button?: string; onRetry?: () => void }

export function Message({ title, text, button, onRetry }: Props) {
  const { t } = useTranslation()
  return (
    <Stack role="alert" gap="sm" maw={480} mx="auto" p="xl" align="flex-start">
      <Title order={1} fz={26}>
        {title}
      </Title>
      <Text>{text}</Text>
      {onRetry && (
        <Button size="md" mih={48} onClick={onRetry}>
          {button ?? t('errors.retry')}
        </Button>
      )}
    </Stack>
  )
}

/** An unknown salon and one with the page switched off look the same; anything else can be tried
 * again. */
export function LoadError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const { t } = useTranslation()
  if (error instanceof ApiError && error.status === 404) {
    return <Message title={t('errors.offTitle')} text={t('errors.off')} />
  }
  // The page sends only what the salon offered, so it no longer does.
  if (error instanceof ApiError && error.status === 400) {
    return (
      <Message
        title={t('errors.changedTitle')}
        text={t('errors.changed')}
        button={t('errors.refresh')}
        onRetry={onRetry}
      />
    )
  }
  return (
    <Message title={t('errors.connectionTitle')} text={t('errors.connection')} onRetry={onRetry} />
  )
}
