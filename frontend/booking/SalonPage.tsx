import { MantineProvider, Skeleton, Stack } from '@mantine/core'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Outlet, ScrollRestoration, useParams } from 'react-router'

import { useOnlineMeRetrieve, useOnlineSalonRetrieve } from './api/generated/endpoints'
import { LoadError } from './components/Message'
import { type Draft, EMPTY_DRAFT } from './draft'
import type { SalonContext } from './salon'
import { cssVariablesResolver, DEFAULT_COLOR, salonTheme } from './theme'

/** Loads the salon and gives the page its colour. */
export function SalonPage() {
  const { t } = useTranslation()
  const { slug = '' } = useParams()
  const { data: salon, error, refetch } = useOnlineSalonRetrieve(slug)
  // On every visit to the page: the six months of a remembered phone start again.
  useOnlineMeRetrieve(slug, { query: { enabled: Boolean(salon) } })
  const [draft, setDraft] = useState(EMPTY_DRAFT)
  const updateDraft = (change: Partial<Draft>) => setDraft((old) => ({ ...old, ...change }))
  const color = salon?.color ?? DEFAULT_COLOR
  const theme = useMemo(() => salonTheme(color), [color])
  return (
    <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver}>
      {salon ? (
        <>
          <title>{t('title', { salon: salon.name })}</title>
          <Outlet
            context={
              {
                slug,
                salon,
                reload: () => void refetch(),
                draft,
                updateDraft,
              } satisfies SalonContext
            }
          />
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
