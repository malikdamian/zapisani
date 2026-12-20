import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'

import { schedulingBlocksPartialUpdate } from '../../api/generated/scheduling/scheduling'
import { formatTimeRange } from '../../lib/format'
import type { BlockEvent } from './blocks'

/** Dragging a block (BLK-2): one occurrence of a series moves alone and becomes an exception;
 * a single block just gets its new time. */
export function useBlockMove() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  return async (event: BlockEvent, start: Date, end: Date) => {
    const { block } = event
    if (
      start.getTime() === new Date(block.starts_at).getTime() &&
      end.getTime() === new Date(block.ends_at).getTime()
    ) {
      return
    }
    const times = { starts_at: start.toISOString(), ends_at: end.toISOString() }
    try {
      await schedulingBlocksPartialUpdate(
        block.block,
        times,
        block.rrule ? { scope: 'this', occurrence_start: block.original_start } : undefined,
      )
      notifications.show({
        message: t(block.rrule ? 'blocks.movedOne' : 'blocks.moved', {
          title: block.title,
          time: formatTimeRange(start, end),
        }),
      })
    } finally {
      await queryClient.invalidateQueries({
        predicate: ({ queryKey }) => String(queryKey[0]).startsWith('/api/scheduling/'),
      })
    }
  }
}
