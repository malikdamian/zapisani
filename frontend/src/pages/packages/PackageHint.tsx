import { Group, Text } from '@mantine/core'
import { IconTicket } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'

import { usePackagesFittingList } from '../../api/generated/packages/packages'
import { useCurrentUser } from '../../auth/useMe'
import { packageOutlook } from './outlook'

type Props = {
  client: number
  /** The day of the visit (YYYY-MM-DD). */
  day: string
  service: number
  adding?: readonly number[]
  saved?: readonly number[]
}

/** "Karnet: zostały 4 z 6" under a service, for whoever closes visits. */
export function PackageHint({ client, day, service, adding, saved }: Props) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const packages = usePackagesFittingList(
    { client, date: day },
    {
      query: {
        enabled: me.permissions.includes('close_visits'),
        meta: { errorHandledInline: true },
      },
    },
  )
  const outlook = packageOutlook(packages.data ?? [], service, adding, saved)
  if (!outlook) return null
  const { left, treatments, needed } = outlook
  return (
    <>
      <Group gap={6} wrap="nowrap" c="brand.8">
        <IconTicket size={14} style={{ flex: 'none' }} />
        <Text size="sm" fw={600}>
          {t('packages.hint.left', { count: left, treatments })}
        </Text>
      </Group>
      {needed > left && (
        <Text size="sm" c="orange.9">
          {t('packages.hint.short', {
            needed: t('packages.treatments', { count: needed }),
            left,
          })}
        </Text>
      )}
    </>
  )
}
