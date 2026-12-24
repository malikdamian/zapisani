import { Anchor, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { useMessagingCareSetsList } from '../../../api/generated/messaging/messaging'
import { messagesTabs } from '../tabs'

/** Which advice clients of this service get, for the service form. */
export function ServiceCareSet({ service }: { service: number }) {
  const { t } = useTranslation()
  const sets = useMessagingCareSetsList()
  if (!sets.data) return null
  const set = sets.data.find((item) => item.services?.includes(service))
  return (
    <Text size="sm">
      {set ? t('care.service.label', { name: set.name }) : t('care.service.none')}{' '}
      {/* A new tab: this form may have changes that are not saved. */}
      <Anchor
        component={Link}
        to={set ? `${messagesTabs.care.path}?set=${set.id}` : messagesTabs.care.path}
        target="_blank"
        size="sm"
        fw={600}
      >
        {t(set ? 'care.service.open' : 'care.service.choose')}
      </Anchor>
    </Text>
  )
}
