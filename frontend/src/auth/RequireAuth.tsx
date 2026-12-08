import { Button, Center, Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Navigate, Outlet, useLocation } from 'react-router'

import { ApiError } from '../api/client'
import { FullPageLoader } from '../components/FullPageLoader'
import { useMe } from './useMe'

/** Shows the nested routes to logged-in people and sends everyone else to the login page. */
export function RequireAuth() {
  const { t } = useTranslation()
  const location = useLocation()
  const me = useMe()

  if (me.isPending) return <FullPageLoader />

  if (me.isError) {
    if (me.error instanceof ApiError && me.error.status === 403) {
      const next = location.pathname + location.search
      const to = next === '/' ? '/login' : `/login?next=${encodeURIComponent(next)}`
      return <Navigate to={to} replace />
    }
    return (
      <Center h="100vh">
        <Stack align="center">
          <Text>{t('errors.loadFailed')}</Text>
          <Button onClick={() => void me.refetch()}>{t('common.retry')}</Button>
        </Stack>
      </Center>
    )
  }

  return <Outlet context={me.data} />
}
