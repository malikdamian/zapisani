import { MantineProvider, Skeleton, Stack } from '@mantine/core'
import { useMemo } from 'react'
import { useTranslation } from 'react-i18next'
import { Outlet, ScrollRestoration, useParams } from 'react-router'

import { useOnlineSalonRetrieve } from './api/generated/endpoints'
import { LoadError } from './components/Message'
import type { SalonContext } from './salon'
import { cssVariablesResolver, DEFAULT_COLOR, salonTheme } from './theme'

/** Loads the salon and gives the page its colour. */
export function SalonPage() {
  const { t } = useTranslation()
  const { slug = '' } = useParams()
  const { data: salon, error, refetch } = useOnlineSalonRetrieve(slug)
  const color = salon?.color ?? DEFAULT_COLOR
  const theme = useMemo(() => salonTheme(color), [color])
  return (
    <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver}>
      {salon ? (
        <>
          <title>{t('title', { salon: salon.name })}</title>
          <Outlet context={{ slug, salon, reload: () => void refetch() } satisfies SalonContext} />
        </>
      ) : error ? (
        <LoadError error={error} onRetry={() => void refetch()} />
      ) : (
        <Stack role="status" aria-label={t('loading')} p={20} maw={680} mx="auto">
          <Skeleton h={64} />
          <Skeleton h={32} w="70%" />
          {[1, 2, 3, 4].map((row) => (
            <Skeleton key={row} h={56} />
          ))}
        </Stack>
      )}
      <ScrollRestoration />
    </MantineProvider>
  )
}
