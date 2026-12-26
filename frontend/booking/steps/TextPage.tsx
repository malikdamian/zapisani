import { Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { StepPage } from '../components/StepPage'
import classes from '../page.module.css'
import { useSalon } from '../salon'

/** The salon's terms or privacy notice, with an address of its own. */
export function TextPage({ name }: { name: 'terms' | 'privacy_notice' }) {
  const { t } = useTranslation()
  const { slug, salon } = useSalon()
  return (
    <StepPage title={t(`texts.${name}`)}>
      <Text style={{ whiteSpace: 'pre-line', overflowWrap: 'anywhere' }}>{salon[name]}</Text>
      <Link className={classes.textButton} to={`/${slug}`}>
        {t('texts.back')}
      </Link>
    </StepPage>
  )
}
