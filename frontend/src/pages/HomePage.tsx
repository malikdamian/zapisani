import { Button, Container, Group, Stack, Text, Title } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'

import { useAuthLogoutCreate } from '../api/generated/auth/auth'
import { useCurrentUser } from '../auth/useMe'

/** A simple start page; the app shell with navigation comes in #8. */
export function HomePage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  const logout = useAuthLogoutCreate({
    mutation: {
      onSuccess: () => {
        queryClient.clear()
        void navigate('/login', { replace: true })
      },
    },
  })

  return (
    <Container size="sm" py="xl">
      <Stack gap="xs">
        <Title order={1}>{t('home.greeting', { name: me.first_name || me.email })}</Title>
        <Text c="dimmed">{t('home.business', { name: me.tenant.name })}</Text>
        <Group mt="md">
          <Button variant="default" loading={logout.isPending} onClick={() => logout.mutate()}>
            {t('home.logout')}
          </Button>
        </Group>
      </Stack>
    </Container>
  )
}
