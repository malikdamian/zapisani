import { Stack, Switch } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'

import {
  getSchedulingSettingsRetrieveQueryKey,
  useSchedulingSettingsPartialUpdate,
  useSchedulingSettingsRetrieve,
} from '../../../api/generated/scheduling/scheduling'
import { BlockKindsSection } from './BlockKindsSection'
import { CheckoutSection } from './CheckoutSection'
import { ClosedDaysSection } from './ClosedDaysSection'
import { OpeningHoursSection } from './OpeningHoursSection'
import { PayrollRatesSection } from './PayrollRatesSection'
import { LoadFailed, Section } from './Section'

/** Ustawienia > Salon: opening hours, closed days, block kinds, time off rules, checkout and
 * payroll rates. */
export function SalonPage() {
  return (
    <Stack gap="lg">
      <OpeningHoursSection />
      <ClosedDaysSection />
      <BlockKindsSection />
      <TimeOffSection />
      <CheckoutSection />
      <PayrollRatesSection />
    </Stack>
  )
}

function TimeOffSection() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const settings = useSchedulingSettingsRetrieve()
  const update = useSchedulingSettingsPartialUpdate({
    mutation: {
      onSuccess: (saved) => {
        queryClient.setQueryData(getSchedulingSettingsRetrieveQueryKey(), saved)
        notifications.show({ color: 'green', message: t('salon.timeOff.saved') })
      },
    },
  })

  return (
    <Section title={t('salon.timeOff.title')}>
      {settings.isError ? (
        <LoadFailed onRetry={() => void settings.refetch()} />
      ) : (
        <Switch
          label={t('salon.timeOff.requiresApproval')}
          description={t('salon.timeOff.requiresApprovalHint')}
          checked={settings.data?.time_off_requires_approval ?? true}
          disabled={!settings.data || update.isPending}
          onChange={(event) =>
            update.mutate({ data: { time_off_requires_approval: event.currentTarget.checked } })
          }
        />
      )}
    </Section>
  )
}
