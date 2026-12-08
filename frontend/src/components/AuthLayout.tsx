import { Container, Paper, Stack, Text, Title } from '@mantine/core'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

type Props = {
  title: string
  description?: string
  children: ReactNode
}

/** A centered card for the pages shown before login. */
export function AuthLayout({ title, description, children }: Props) {
  const { t } = useTranslation()

  return (
    <Container size={420} py={80}>
      <Text ta="center" fw={700} size="xl" c="dimmed">
        {t('app.name')}
      </Text>
      <Paper withBorder shadow="sm" p="xl" mt="md" radius="md">
        <Stack gap="md">
          <Title order={2} size="h3">
            {title}
          </Title>
          {description && (
            <Text size="sm" c="dimmed">
              {description}
            </Text>
          )}
          {children}
        </Stack>
      </Paper>
    </Container>
  )
}
