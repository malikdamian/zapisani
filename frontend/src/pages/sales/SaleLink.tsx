import { Anchor, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import type { RevenueSale } from '../../api/generated/model'

/** Where an entry written by checkout comes from (ADR 009): its visit or a front-desk sale. */
export function SaleLink({ sale }: { sale: RevenueSale }) {
  const { t } = useTranslation()
  const what = [sale.client_name, sale.items.join(', ')].filter(Boolean).join(' · ')
  const target = sale.booking
    ? `/calendar?date=${sale.performed_on}&visit=${sale.booking}`
    : sale.client
      ? `/clients/${sale.client}`
      : null
  const label = t(sale.booking ? 'sales.fromVisit' : 'sales.fromFrontDesk')
  return (
    <Text size="xs" c="dimmed" component="div" onClick={(event) => event.stopPropagation()}>
      {target ? (
        <Anchor component={Link} to={target} size="xs">
          {label}
        </Anchor>
      ) : (
        label
      )}
      {what && ` · ${what}`}
    </Text>
  )
}
