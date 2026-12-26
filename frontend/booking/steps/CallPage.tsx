import { Button, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Navigate } from 'react-router'

import { formatPhone } from '../../src/lib/format'
import { StepPage } from '../components/StepPage'
import { openingHoursText } from '../openingHours'
import { phoneLink, useSalon, useStepLink } from '../salon'

/** This visit can only be booked by phone: the client is blocked or has reached a limit. */
export function CallPage() {
  const { t } = useTranslation()
  const { salon, draft } = useSalon()
  const link = useStepLink()
  const { refusal } = draft
  if (!refusal) return <Navigate to={link('details')} replace />
  return (
    <StepPage title={t('call.title')} back={{ step: 'time', label: '' }}>
      <Text>{refusal.code === 'blocked' ? t('call.blocked') : refusal.detail}</Text>
      {salon.opening_hours.length > 0 && (
        <Text c="dimmed">{t('call.hours', { hours: openingHoursText(salon.opening_hours) })}</Text>
      )}
      {salon.phone && (
        <Button component="a" href={phoneLink(salon.phone)} size="md" mih={52} radius={14}>
          {t('call.button', { phone: formatPhone(salon.phone) })}
        </Button>
      )}
    </StepPage>
  )
}
