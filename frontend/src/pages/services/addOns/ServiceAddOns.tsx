import { Anchor, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { useServicesAddOnsList } from '../../../api/generated/services/services'
import { servicesTabs } from '../tabs'
import { addOnsOf } from './addOns'

/** The extras of this service, for the service form. */
export function ServiceAddOns({ service }: { service: number }) {
  const { t } = useTranslation()
  const addOns = useServicesAddOnsList()
  if (!addOns.data) return null
  const names = addOnsOf(service, addOns.data).map((addOn) => addOn.name)
  return (
    <Text size="sm">
      {names.length
        ? t('addOns.service.label', { names: names.join(', ') })
        : t('addOns.service.none')}{' '}
      {/* A new tab: this form may have changes that are not saved. */}
      <Anchor component={Link} to={servicesTabs.addOns.path} target="_blank" size="sm" fw={600}>
        {t('addOns.service.open')}
      </Anchor>
    </Text>
  )
}
