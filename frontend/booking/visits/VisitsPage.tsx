import { Button, Paper, Skeleton, Text, Title } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { formatPhone } from '../../src/lib/format'
import { ApiError } from '../api/client'
import {
  getOnlineVisitsListQueryKey,
  onlineLogoutCreate,
  useOnlineVisitsList,
} from '../api/generated/endpoints'
import type { OnlineVisit } from '../api/generated/model'
import { useAction, useRememberedClient } from '../client'
import { LoadError } from '../components/Message'
import { Notice } from '../components/Notice'
import { StepPage } from '../components/StepPage'
import { TextButton } from '../components/TextButton'
import { bookAgainLink, useSalon } from '../salon'
import { useVisitText } from '../visitText'
import { CallToCancel } from './CallToCancel'
import { PhoneLogin } from './PhoneLogin'

/** "Twoje wizyty": those booked online from the client's number. */
export function VisitsPage() {
  const { t } = useTranslation()
  const { slug, updateDraft } = useSalon()
  const { client, isPending, forget } = useRememberedClient()
  const cache = useQueryClient()
  const { run, error } = useAction()
  const [isLoggedOut, setLoggedOut] = useState(false)

  const logout = () =>
    run(async () => {
      await onlineLogoutCreate(slug)
      cache.removeQueries({ queryKey: getOnlineVisitsListQueryKey(slug) })
      updateDraft({ firstName: '', lastName: '', phone: '', check: null })
      forget()
      setLoggedOut(true)
    })

  if (isLoggedOut) {
    return (
      <StepPage title={t('visits.loggedOutTitle')} action={null}>
        <Text>{t('visits.loggedOut')}</Text>
        <Button component={Link} to={`/${slug}`} size="md" mih={52} radius={14}>
          {t('visits.bookFirst')}
        </Button>
      </StepPage>
    )
  }
  return (
    <StepPage
      title={t('visits.title')}
      action={
        client.phone && <TextButton onClick={() => void logout()}>{t('visits.logout')}</TextButton>
      }
    >
      {error && <Notice color="red">{error}</Notice>}
      {isPending ? (
        <Skeleton h={160} radius="md" aria-label={t('loading')} />
      ) : client.phone ? (
        <VisitList phone={client.phone} />
      ) : (
        <PhoneLogin />
      )}
    </StepPage>
  )
}

function VisitList({ phone }: { phone: string }) {
  const { t } = useTranslation()
  const { slug, salon } = useSalon()
  const { data: visits, error, refetch } = useOnlineVisitsList(slug)
  const [openedAt] = useState(() => Date.now())
  if (!visits) {
    if (error instanceof ApiError && error.status === 401) return <PhoneLogin />
    if (error) return <LoadError error={error} onRetry={() => void refetch()} />
    return <Skeleton h={160} radius="md" aria-label={t('loading')} />
  }

  const isAhead = (visit: OnlineVisit) => Date.parse(visit.starts_at) > openedAt
  const ahead = visits.filter(isAhead)
  const earlier = visits.filter((visit) => !isAhead(visit))
  return (
    <>
      {ahead.length === 0 && <Text>{t('visits.empty')}</Text>}
      {ahead.map((visit) => (
        <VisitCard key={visit.key} visit={visit}>
          {visit.cancel_until ? (
            <Button
              component={Link}
              to={`/${slug}/w#${visit.key}`}
              state={{ asks: true }}
              variant="default"
              mih={48}
              mt={10}
              radius={14}
              fullWidth
            >
              {t('visits.cancel')}
            </Button>
          ) : (
            <CallToCancel />
          )}
        </VisitCard>
      ))}
      {earlier.length > 0 && (
        <Title order={2} fz={18}>
          {t('visits.earlier')}
        </Title>
      )}
      {earlier.map((visit) => (
        <VisitCard key={visit.key} visit={visit}>
          <Button
            component={Link}
            to={bookAgainLink(slug, salon, visit)}
            variant="default"
            mih={48}
            mt={10}
            radius={14}
            fullWidth
          >
            {t('visits.again')}
          </Button>
        </VisitCard>
      ))}
      <Text size="sm" c="dimmed">
        {t('visits.which', { phone: formatPhone(phone) })}
      </Text>
      <Button component={Link} to={`/${slug}`} size="md" mih={52} radius={14}>
        {t('visits.new')}
      </Button>
    </>
  )
}

function VisitCard({ visit, children }: { visit: OnlineVisit; children: ReactNode }) {
  const { when, names, details } = useVisitText()(visit)
  return (
    <Paper component="article" withBorder p="md" radius={16}>
      <Text fw={700} fz={18}>
        {when}
      </Text>
      <Text>{names}</Text>
      <Text c="dimmed">{details.join(', ')}</Text>
      {children}
    </Paper>
  )
}
