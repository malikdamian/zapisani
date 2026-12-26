import { Anchor, Box, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import { formatPhone } from '../../src/lib/format'
import classes from '../page.module.css'
import { phoneLink, useSalon } from '../salon'

/** Instead of the button, when it is too late to cancel online. */
export function CallToCancel() {
  const { t } = useTranslation()
  const { salon } = useSalon()
  return (
    <Box mt={10}>
      <Text>{t('done.callToCancel')}</Text>
      {salon.phone && (
        <Anchor className={classes.link} href={phoneLink(salon.phone)}>
          {formatPhone(salon.phone)}
        </Anchor>
      )}
    </Box>
  )
}
