import { Badge, Group, Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { Package } from '../../api/generated/model'
import { formatDay, formatPrice } from '../../lib/format'
import { endsSoon, todayInApp } from '../vouchers/vouchers'
import { PackageDots } from './PackageDots'
import { owesMoney, PACKAGE_STATUS_COLOR } from './packages'

export function PackageName({ item }: { item: Package }) {
  const { t } = useTranslation()
  return (
    <Text size="sm">
      {t('packages.nameWithCount', {
        name: item.name,
        treatments: t('packages.treatments', { count: item.treatments }),
      })}
    </Text>
  )
}

export function TreatmentsLeft({ item }: { item: Package }) {
  const { t } = useTranslation()
  return (
    <Stack gap={5}>
      <Group gap="xs">
        <Text size="sm">{t('packages.left', { left: item.left, count: item.treatments })}</Text>
        {item.status !== 'active' && (
          <Badge color={PACKAGE_STATUS_COLOR[item.status]} variant="light" miw="max-content">
            {t(`packages.status.${item.status}`)}
          </Badge>
        )}
      </Group>
      <PackageDots treatments={item.treatments} left={item.left} />
    </Stack>
  )
}

export function ValidUntil({ item }: { item: Package }) {
  const soon = item.status === 'active' && endsSoon(item.valid_until, todayInApp())
  return (
    <Text size="sm" c={soon ? 'red.8' : undefined}>
      {formatDay(item.valid_until)}
    </Text>
  )
}

export function Owed({ item }: { item: Package }) {
  const { t } = useTranslation()
  if (!owesMoney(item)) return null
  return (
    <Text size="sm" fw={600} c="orange.9">
      {t('packages.owed', { amount: formatPrice(item.owed) })}
    </Text>
  )
}
