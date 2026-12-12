import { Group, Text, Tooltip } from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import type { EventProps } from 'react-big-calendar'

import { formatPhone, formatTime } from '../../lib/format'
import { clientName } from '../clients/clients'
import { type CalendarEvent, isActive } from './calendar'
import classes from './CalendarPage.module.css'

export function VisitTile({ event }: EventProps<CalendarEvent>) {
  const { t } = useTranslation()
  const client = event.booking.client_info
  const name = clientName(client)
  const time = formatTime(event.item.starts_at)
  const phone = client.phone ? formatPhone(client.phone) : ''
  const crossed = isActive(event.booking.status) ? undefined : 'line-through'
  const tip = [`${time} ${name}`, event.serviceName, phone].filter(Boolean).join(' · ')

  return (
    <Tooltip label={tip} openDelay={300} multiline maw={280}>
      <div className={classes.tile}>
        <Group gap={4} wrap="nowrap">
          <Text size="xs" fw={700} style={{ flex: 'none' }}>
            {time}
          </Text>
          <Text size="xs" fw={500} truncate td={crossed}>
            {name}
          </Text>
          {client.alert && (
            <IconAlertTriangle
              size={14}
              color="var(--mantine-color-orange-8)"
              aria-label={t('calendar.alert')}
              style={{ flex: 'none' }}
            />
          )}
        </Group>
        {!event.short && (
          <>
            <Text size="xs" truncate td={crossed}>
              {event.serviceName}
            </Text>
            {phone && (
              <Text size="xs" c="dimmed" truncate>
                {phone}
              </Text>
            )}
          </>
        )}
      </div>
    </Tooltip>
  )
}
