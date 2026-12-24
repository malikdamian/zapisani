import { useTranslation } from 'react-i18next'

import type { FormTemplate } from '../../../api/generated/model'
import { formState } from './forms'

export function useFormStateLabel(): (template: FormTemplate) => string {
  const { t } = useTranslation()
  return (template) => {
    if (template.is_archived) return t('forms.states.archived')
    const state = formState(template)
    return 'number' in state
      ? t(`forms.states.${state.key}`, { number: state.number })
      : t(`forms.states.${state.key}`)
  }
}
