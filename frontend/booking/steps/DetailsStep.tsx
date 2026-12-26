import { Button, Paper, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Navigate } from 'react-router'

import { formatPhone } from '../../src/lib/format'
import { StepPage } from '../components/StepPage'
import { phoneLink, useSalon, useStepLink } from '../salon'
import { useSummary } from '../summary'

export function DetailsStep() {
  const { t } = useTranslation()
  const { salon } = useSalon()
  const link = useStepLink()
  const summary = useSummary()
  if (!summary.when) return <Navigate to={link('time')} replace />
  return (
    <StepPage title={t('details.title')} back={{ step: 'time', label: t('steps.details') }}>
      <Paper p="md" radius={16} bg="salon.0">
        <Text fw={700} fz={18}>
          {summary.when}
        </Text>
        <Text>{summary.names}</Text>
        <Text>{[summary.person, summary.length, summary.total].join(', ')}</Text>
      </Paper>
      <Text>{t('details.call')}</Text>
      {salon.phone && (
        <Button component="a" href={phoneLink(salon.phone)} size="md" mih={52} radius={14}>
          {t('details.callButton', { phone: formatPhone(salon.phone) })}
        </Button>
      )}
    </StepPage>
  )
}
