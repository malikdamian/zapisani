import { Group, Text, Tooltip } from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import type { EventProps } from 'react-big-calendar'

import { formatHour, formatPhone, formatTimeRange } from '../../lib/format'
import { clientName } from '../clients/clients'
import { type CalendarEvent, isActive } from './calendar'
import classes from './CalendarPage.module.css'

export function VisitTile({ event }: EventProps<CalendarEvent>) {
  const { t } = useTranslation()
  const { booking, item } = event
  const client = booking.client_info
  const name = clientName(client)
  const range = formatTimeRange(item.starts_at, item.ends_at)
  const crossed = isActive(booking.status) ? undefined : 'line-through'
  const status = booking.cancel_reason
    ? t(`visitPanel.cancelled.${booking.cancel_reason}`)
    : t(`visitStatus.${booking.status}`)
  const tip = [
    `${range} ${name}`,
    event.serviceName,
    client.phone && formatPhone(client.phone),
    status,
  ]
    .filter(Boolean)
    .join(' · ')
  const alert = client.alert && (
    <IconAlertTriangle
      size={14}
      color="var(--mantine-color-orange-8)"
      aria-label={t('calendar.alert')}
      style={{ flex: 'none' }}
    />
  )

  return (
    <Tooltip label={tip} openDelay={300} multiline maw={280}>
      <div className={classes.tile}>
        {event.short ? (
          <Group gap={4} wrap="nowrap">
            <Text size="xs" fw={700} style={{ flex: 'none' }}>
              {formatHour(item.starts_at)}
            </Text>
            <Text size="xs" fw={500} truncate td={crossed}>
              {client.last_name || name}
            </Text>
            {alert}
          </Group>
        ) : (
          <>
            <Text size="xs" fw={700} td={crossed}>
              {range}
            </Text>
            <Group gap={4} wrap="nowrap">
              <Text size="xs" fw={500} truncate td={crossed}>
                {name}
              </Text>
              {alert}
            </Group>
            <Text size="xs" truncate td={crossed}>
              {event.serviceName}
            </Text>
          </>
        )}
      </div>
    </Tooltip>
  )
}
