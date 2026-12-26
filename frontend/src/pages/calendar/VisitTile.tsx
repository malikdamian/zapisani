import { Group, Text, Tooltip } from '@mantine/core'
import { IconLink } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import type { EventProps } from 'react-big-calendar'

import { seesVisitDetails } from '../../auth/access'
import { useCurrentUser } from '../../auth/useMe'
import { formatHour, formatPhone, formatTimeRange } from '../../lib/format'
import { clientName } from '../clients/clients'
import { type CalendarEvent, isStruckThrough, itemPart } from './calendar'
import classes from './CalendarPage.module.css'
import { VisitIcon } from './VisitIcons'

export function VisitTile({ event }: EventProps<CalendarEvent>) {
  const { t } = useTranslation()
  const { booking, item } = event
  const details = seesVisitDetails(useCurrentUser())
  const client = booking.client_info
  const name = clientName(client)
  const range = formatTimeRange(item.starts_at, item.ends_at)
  const crossed = isStruckThrough(booking.status) ? 'line-through' : undefined
  const status = booking.cancel_reason
    ? t(`visitPanel.cancelled.${booking.cancel_reason}`)
    : t(`visitStatus.${booking.status}`)
  const part = details ? itemPart(booking, item) : null
  const chain = part && (
    <Group gap={2} wrap="nowrap" style={{ flex: 'none' }}>
      <IconLink size={12} aria-hidden />
      <Text size="xs" fw={500} lh={1.1} aria-label={t('calendar.part', part)}>
        {part.index}/{part.count}
      </Text>
    </Group>
  )
  const tip = [
    `${range} ${name}`,
    event.serviceName,
    part && t('calendar.part', part),
    client.phone && formatPhone(client.phone),
    details && status,
    ...event.icons
      .filter(
        (icon) => ['overdue', 'firstVisit', 'online'].includes(icon) || icon.startsWith('form'),
      )
      .map((icon) => t(`calendar.icons.${icon}`)),
    booking.note && t('calendar.noteTip', { note: booking.note }),
  ]
    .filter(Boolean)
    .join(' · ')
  // The alert stays next to the name; the other icons end the first line.
  const alert = event.icons.includes('alert') && <VisitIcon name="alert" />
  const icons = event.icons.filter((icon) => icon !== 'alert')

  return (
    // Below the tile, so it does not cover the column headers.
    <Tooltip
      label={tip}
      position="bottom"
      openDelay={300}
      multiline
      maw={280}
      disabled={event.opened}
    >
      <div
        className={classes.tile}
        onMouseEnter={() => event.onHover?.(booking.id)}
        onMouseLeave={() => event.onHover?.(null)}
      >
        {event.short ? (
          <Group gap={4} wrap="nowrap">
            <Text size="xs" fw={700} style={{ flex: 'none' }} className={classes.when}>
              {formatHour(item.starts_at)}
            </Text>
            <Text size="xs" fw={500} truncate td={crossed}>
              {details ? client.last_name || name : name}
            </Text>
            {alert}
            {/* With details the service is in the panel; the icons need the room. */}
            {!details && (
              <Text size="xs" truncate td={crossed}>
                {event.serviceName}
              </Text>
            )}
            {/* In half a column the icons give way before the name. */}
            <Group gap={4} wrap="nowrap" className={classes.icons} style={{ flexShrink: 1000 }}>
              {icons.map((icon) => (
                <VisitIcon key={icon} name={icon} />
              ))}
              {chain}
            </Group>
          </Group>
        ) : (
          <>
            <Group gap={4} wrap="nowrap">
              <Text
                size="xs"
                fw={700}
                lh={1.1}
                td={crossed}
                className={classes.when}
                style={{ flex: 'none' }}
              >
                {range}
              </Text>
              {chain}
              <Group gap={2} wrap="nowrap" ml="auto" className={classes.icons}>
                {icons.map((icon) => (
                  <VisitIcon key={icon} name={icon} />
                ))}
              </Group>
            </Group>
            <Group gap={4} wrap="nowrap">
              <Text size="xs" fw={500} lh={1.1} truncate td={crossed}>
                {name}
              </Text>
              {alert}
            </Group>
            <Text size="xs" lh={1.1} td={crossed} className={classes.service}>
              {event.serviceName}
            </Text>
          </>
        )}
      </div>
    </Tooltip>
  )
}
