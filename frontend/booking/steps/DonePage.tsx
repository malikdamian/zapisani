import { Box, Button, Paper, SimpleGrid, Skeleton, Text, ThemeIcon } from '@mantine/core'
import { IconCheck } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { Link, Navigate, useLocation } from 'react-router'

import { formatPhone } from '../../src/lib/format'
import { useOnlineVisitRetrieve } from '../api/generated/endpoints'
import { calendarFile, saveFile } from '../calendarFile'
import { ChosenVisit } from '../components/ChosenVisit'
import { LoadError } from '../components/Message'
import { StepPage } from '../components/StepPage'
import classes from '../page.module.css'
import { useSalon, visitQueryKey } from '../salon'
import { useVisitText } from '../visitText'

/** The key of the visit is after "#", so a reload shows it again and no server sees it. */
export function DonePage() {
  const { t } = useTranslation()
  const { slug, salon } = useSalon()
  const text = useVisitText()
  const key = useLocation().hash.slice(1)
  const {
    data: visit,
    error,
    refetch,
  } = useOnlineVisitRetrieve(slug, {
    query: { queryKey: visitQueryKey(slug, key), enabled: Boolean(key) },
    request: { headers: { 'Visit-Key': key } },
  })
  if (!key || visit?.is_cancelled) return <Navigate to={`/${slug}`} replace />
  if (error && !visit) return <LoadError error={error} onRetry={() => void refetch()} />
  if (!visit) {
    return (
      <StepPage title={t('done.title')}>
        <Skeleton h={160} radius="md" aria-label={t('loading')} />
      </StepPage>
    )
  }

  const visitText = text(visit)
  const saveToCalendar = () =>
    saveFile(
      calendarFile({
        id: visit.key,
        start: visit.starts_at,
        end: visit.ends_at,
        title: t('done.calendarTitle', { services: visitText.names, salon: salon.name }),
        place: salon.address,
        text: salon.phone ? t('done.calendarText', { phone: formatPhone(salon.phone) }) : '',
      }),
      t('done.fileName'),
      'text/calendar;charset=utf-8',
    )

  return (
    <StepPage title={t('done.title')} icon={<DoneIcon />}>
      <Text>{t('done.text')}</Text>
      <ChosenVisit {...visitText} />
      <Paper withBorder p="md" radius={16}>
        <Text fw={700}>{salon.name}</Text>
        {salon.address && <Text>{salon.address}</Text>}
        {salon.phone && <Text c="dimmed">{formatPhone(salon.phone)}</Text>}
      </Paper>
      <SimpleGrid cols={salon.address ? 2 : 1} spacing={10}>
        <Button variant="default" px={8} mih={48} radius={14} onClick={saveToCalendar}>
          {t('done.calendar')}
        </Button>
        {salon.address && (
          <Button
            variant="default"
            px={8}
            mih={48}
            radius={14}
            component="a"
            target="_blank"
            rel="noopener noreferrer"
            href={`https://www.google.com/maps/dir/?${new URLSearchParams({
              api: '1',
              destination: `${salon.name}, ${salon.address}`,
            })}`}
          >
            {t('done.directions')}
          </Button>
        )}
      </SimpleGrid>
      <Text fz={15} c="dimmed">
        {visit.cancel_until
          ? t('done.cancel', { count: salon.cancel_limit_hours })
          : t('done.callToCancel')}
      </Text>
      <Box>
        <Link className={classes.textButton} to={`/${slug}`}>
          {t('done.another')}
        </Link>
      </Box>
    </StepPage>
  )
}

function DoneIcon() {
  return (
    <ThemeIcon size={72} radius={36} aria-hidden>
      <IconCheck size={36} stroke={2.6} />
    </ThemeIcon>
  )
}
