import { MantineProvider } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import { Message } from './components/Message'
import { DEFAULT_COLOR, salonTheme } from './theme'

export function NotFound() {
  const { t } = useTranslation()
  return (
    <MantineProvider theme={salonTheme(DEFAULT_COLOR)}>
      <Message title={t('errors.offTitle')} text={t('errors.off')} />
    </MantineProvider>
  )
}
