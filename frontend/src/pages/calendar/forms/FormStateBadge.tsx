import { Badge } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { VisitFormStateEnum } from '../../../api/generated/model'
import { STATE_COLORS } from './formState'

export function FormStateBadge({ state }: { state: VisitFormStateEnum }) {
  const { t } = useTranslation()
  return (
    <Badge color={STATE_COLORS[state]} variant="light" tt="none" style={{ flex: 'none' }}>
      {t(`visitForms.states.${state}`)}
    </Badge>
  )
}
