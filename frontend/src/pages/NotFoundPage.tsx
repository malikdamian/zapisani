import { Button, Paper, Stack, Text, Title } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

/** An address the app does not know, e.g. an old bookmark. */
export function NotFoundPage() {
  const { t } = useTranslation()
  return (
    <Paper withBorder p="xl" radius="md">
      <Stack align="flex-start">
        <Title order={1} size="h2">
          {t('notFound.title')}
        </Title>
        <Text c="dimmed">{t('notFound.description')}</Text>
        <Button component={Link} to="/calendar">
          {t('notFound.calendar')}
        </Button>
      </Stack>
    </Paper>
  )
}
