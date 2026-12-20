import { Group, Text } from '@mantine/core'
import { IconRepeat } from '@tabler/icons-react'
import type { EventProps } from 'react-big-calendar'
import { useTranslation } from 'react-i18next'

import { formatTimeRange } from '../../lib/format'
import type { BlockEvent } from './blocks'
import classes from './CalendarPage.module.css'

/** A block's tile: hatched in the kind's colour, with its name and time (mockup "Kalendarz"). */
export function BlockTile({ event }: EventProps<BlockEvent>) {
  const { t } = useTranslation()
  const { block } = event
  const time = block.all_day ? t('blocks.allDay') : formatTimeRange(block.starts_at, block.ends_at)
  return (
    <div className={classes.tile} title={`${block.title} · ${time}`}>
      <Group gap={4} wrap="nowrap">
        <Text size="xs" fw={700} className={classes.when} style={{ flex: 'none' }}>
          {time}
        </Text>
        {block.rrule && (
          <IconRepeat size={12} aria-label={t('blocks.repeats')} style={{ flex: 'none' }} />
        )}
      </Group>
      <Text size="xs" fw={500} truncate>
        {block.title}
      </Text>
    </div>
  )
}
