import { Button, Skeleton, Text } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation, useNavigate } from 'react-router'

import { ApiError } from '../api/client'
import {
  getOnlineVisitsListQueryKey,
  onlineVisitCancel,
  useOnlineVisitRetrieve,
} from '../api/generated/endpoints'
import type { OnlineVisit } from '../api/generated/model'
import { useAction } from '../client'
import { ChosenVisit } from '../components/ChosenVisit'
import { LoadError } from '../components/Message'
import { Notice } from '../components/Notice'
import { StepPage } from '../components/StepPage'
import { bookAgainLink, useSalon, visitQueryKey } from '../salon'
import { useVisitText } from '../visitText'
import { CallToCancel } from './CallToCancel'

/** The link from an SMS: one visit, without a login. Its key is after "#", so it does not reach
 * the server's logs. */
export function VisitPage() {
  const { t } = useTranslation()
  const { slug } = useSalon()
  const key = useLocation().hash.slice(1)
  const {
    data: visit,
    error,
    refetch,
  } = useOnlineVisitRetrieve(slug, {
    query: { queryKey: visitQueryKey(slug, key), enabled: Boolean(key) },
    request: { headers: { 'Visit-Key': key } },
  })
  if (visit) return <LoadedVisit key={key} visit={visit} />
  if (!key || (error instanceof ApiError && error.status === 404)) {
    return (
      <StepPage title={t('visit.endedTitle')}>
        <Text>{t('visit.ended')}</Text>
        <Button component={Link} to={`/${slug}`} size="md" mih={52} radius={14}>
          {t('visits.new')}
        </Button>
      </StepPage>
    )
  }
  return (
    <StepPage title={t('visit.title')}>
      {error ? (
        <LoadError error={error} onRetry={() => void refetch()} />
      ) : (
        <Skeleton h={160} radius="md" aria-label={t('loading')} />
      )}
    </StepPage>
  )
}

function LoadedVisit({ visit }: { visit: OnlineVisit }) {
  const { t } = useTranslation()
  const { slug, salon } = useSalon()
  const cache = useQueryClient()
  const navigate = useNavigate()
  // From "Twoje wizyty" the client has already pressed "Odwołaj wizytę".
  const isFromList = Boolean((useLocation().state as { asks?: boolean } | null)?.asks)
  const [isAsking, setAsking] = useState(isFromList)
  const [wasCancelledNow, setCancelledNow] = useState(false)
  const { run, isRunning, error } = useAction()
  const text = useVisitText()(visit)

  const cancel = () =>
    run(async () => {
      const cancelled = await onlineVisitCancel(slug, { headers: { 'Visit-Key': visit.key } })
      cache.setQueryData(visitQueryKey(slug, visit.key), cancelled)
      void cache.invalidateQueries({ queryKey: getOnlineVisitsListQueryKey(slug) })
      // The hour is free again.
      void cache.invalidateQueries({ queryKey: [`/api/public/${slug}/times/`] })
      setCancelledNow(true)
    })

  if (visit.is_cancelled) {
    return (
      <StepPage key="cancelled" title={t('visit.cancelledTitle')}>
        <Text>
          {t(wasCancelledNow ? 'visit.cancelledNow' : 'visit.cancelled', { when: text.whenInText })}
        </Text>
        <Button
          component={Link}
          to={bookAgainLink(slug, salon, visit)}
          size="md"
          mih={52}
          radius={14}
        >
          {t('visit.anotherTime')}
        </Button>
      </StepPage>
    )
  }
  if (isAsking && visit.cancel_until) {
    return (
      <StepPage key="asking" title={t('visit.askTitle')}>
        <ChosenVisit {...text} />
        <Text>{t('visit.ask')}</Text>
        {error && <Notice color="red">{error}</Notice>}
        <Button
          color="red.9"
          size="md"
          mih={52}
          radius={14}
          loading={isRunning}
          onClick={() => void cancel()}
        >
          {t('visit.yes')}
        </Button>
        <Button
          variant="default"
          mih={48}
          radius={14}
          disabled={isRunning}
          onClick={() => (isFromList ? void navigate(`/${slug}/visits`) : setAsking(false))}
        >
          {t('visit.no')}
        </Button>
      </StepPage>
    )
  }
  return (
    <StepPage key="visit" title={t('visit.title')}>
      <ChosenVisit {...text} />
      {visit.cancel_until ? (
        <Button variant="default" mih={48} radius={14} onClick={() => setAsking(true)}>
          {t('visits.cancel')}
        </Button>
      ) : (
        <CallToCancel />
      )}
    </StepPage>
  )
}
