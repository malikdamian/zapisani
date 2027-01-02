import { Box } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Navigate } from 'react-router'

import { useAction, useBook } from '../client'
import { ChosenVisit } from '../components/ChosenVisit'
import { CodeForm } from '../components/CodeForm'
import { StepPage } from '../components/StepPage'
import { useGoTo, useSalon, useStepLink } from '../salon'
import { useSummary } from '../summary'

const FORM = 'code'

export function CodeStep() {
  const { t } = useTranslation()
  const { draft } = useSalon()
  const link = useStepLink()
  const goTo = useGoTo()
  const summary = useSummary()
  const book = useBook()
  const action = useAction()

  if (!draft.check || !summary.when) return <Navigate to={link('details')} replace />
  return (
    <StepPage
      title={t('code.title')}
      back={{ step: 'details', label: t('step', { number: 4, all: 4 }) }}
      next={{ form: FORM, label: t('details.book'), isLoading: action.isRunning }}
    >
      <CodeForm
        id={FORM}
        check={draft.check}
        action={action}
        onProved={() => book(draft)}
        onChangeNumber={() => goTo('details')}
      />
      <Box hiddenFrom="md">
        <ChosenVisit
          when={summary.when}
          names={summary.names}
          details={[summary.person, summary.length, summary.total]}
        />
      </Box>
    </StepPage>
  )
}
