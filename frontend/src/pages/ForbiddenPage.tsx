import { Anchor, Paper, Stack, Text, Title } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

export function ForbiddenPage() {
  const { t } = useTranslation()

  return (
    <Stack>
      <Title order={1} size="h2">
        {t('forbidden.title')}
      </Title>
      <Paper withBorder p="xl">
        <Stack gap="xs" align="flex-start">
          <Text>{t('forbidden.description')}</Text>
          <Anchor component={Link} to="/">
            {t('forbidden.back')}
          </Anchor>
        </Stack>
      </Paper>
    </Stack>
  )
}
