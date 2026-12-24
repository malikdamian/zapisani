import { Alert, Text } from '@mantine/core'
import { IconFileAlert } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'

import type { Booking } from '../../../api/generated/model'

/** At the checkout: what is wrong with the form. It never stops anyone. */
export function FormWarning({ state }: { state: Booking['form_state'] }) {
  const { t } = useTranslation()
  if (state === null || state === 'signed') return null
  const kind = state === 'to_check' || state === 'not_done' ? state : 'missing'
  return (
    <Alert color="orange" variant="light" icon={<IconFileAlert size={16} />}>
      <Text size="sm">{t(`visitForms.checkout.${kind}`)}</Text>
    </Alert>
  )
}
