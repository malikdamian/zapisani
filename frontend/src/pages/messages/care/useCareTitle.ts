import { useTranslation } from 'react-i18next'

import type { CareMomentEnum } from '../../../api/generated/model'

/** "28 dni przed", "Z przypomnieniem", "Po wizycie". */
export function useCareTitle(): (message: {
  moment: CareMomentEnum
  days: number | '' | null
}) => string {
  const { t } = useTranslation()
  return ({ moment, days }) => {
    if (moment !== 'before') return t(`care.title.${moment}`)
    return days ? t('care.title.before', { count: days }) : t('care.title.beforeEmpty')
  }
}
