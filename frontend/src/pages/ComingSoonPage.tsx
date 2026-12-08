import { Paper, Stack, Text, Title } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { ModuleKey } from '../layout/modules'

export function ComingSoonPage({ moduleKey }: { moduleKey: ModuleKey }) {
  const { t } = useTranslation()

  return (
    <Stack>
      <Title order={1} size="h2">
        {t(`modules.${moduleKey}`)}
      </Title>
      <Paper withBorder p="xl">
        <Text fw={600}>{t('comingSoon.title')}</Text>
        <Text c="dimmed">{t('comingSoon.description')}</Text>
      </Paper>
    </Stack>
  )
}
