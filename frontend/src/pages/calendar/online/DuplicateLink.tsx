import { Anchor, Group } from '@mantine/core'
import { IconUsers } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { useClientsDuplicatesList } from '../../../api/generated/clients/clients'
import type { Booking } from '../../../api/generated/model'
import { readsClients } from '../../../auth/access'
import { useCurrentUser } from '../../../auth/useMe'

/** Online a client gets a new card when the name differs from the one the salon has. */
export function DuplicateLink({ booking }: { booking: Booking }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const mayBeNew = booking.source === 'online' && booking.first_visit
  const duplicates = useClientsDuplicatesList({
    query: { enabled: mayBeNew && readsClients(me), meta: { errorHandledInline: true } },
  })
  const client = booking.client
  if (
    !mayBeNew ||
    !duplicates.data?.some((pair) => [pair.first.id, pair.second.id].includes(client))
  )
    return null
  return (
    <Anchor component={Link} to={`/clients/duplicates?client=${client}`} size="sm">
      <Group component="span" gap={4} wrap="nowrap">
        <IconUsers size={14} style={{ flex: 'none' }} />
        {t('onlineNews.duplicate')}
      </Group>
    </Anchor>
  )
}
