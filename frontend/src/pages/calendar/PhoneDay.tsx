import {
  ActionIcon,
  Affix,
  Box,
  Button,
  ColorSwatch,
  Group,
  Paper,
  ScrollArea,
  Skeleton,
  Stack,
  Text,
  UnstyledButton,
  getDefaultZIndex,
} from '@mantine/core'
import { IconAlertTriangle, IconLink, IconPlus, IconRepeat } from '@tabler/icons-react'
import dayjs from 'dayjs'
import { type TouchEvent, useRef } from 'react'
import { useTranslation } from 'react-i18next'

import type {
  BlockOccurrence,
  Booking,
  ScheduleCalendar,
  StaffMember,
} from '../../api/generated/model'
import { formatTime, formatTimeRange } from '../../lib/format'
import { clientName } from '../clients/clients'
import { withAddOnNames } from './addOns'
import {
  dayAgenda,
  isActive,
  itemPart,
  type LoadState,
  type PhoneStatus,
  phoneStatus,
  shiftDate,
  pickerName,
  statusColor,
  tileIcons,
  viewRange,
  visitItems,
} from './calendar'
import { LoadFailed } from './LoadFailed'
import { VisitIcon } from './VisitIcons'
import type { VisitDraft } from './VisitModal'

// A sideways move this long changes the day.
const SWIPE_PX = 60
const NO_COLOR = '#E9ECEF'
const PLACEHOLDER_HEIGHTS = [64, 40, 64, 64]

type Props = {
  date: Date
  onDate: (date: Date) => void
  people: readonly StaffMember[]
  person: number | undefined
  onPerson: (person: number) => void
  schedule: ScheduleCalendar | undefined
  bookings: readonly Booking[]
  /** The person's block occurrences of the day. */
  blocks: readonly BlockOccurrence[]
  /** Whether the user sees more of a visit than the hour, the client and the service. */
  details: boolean
  state: LoadState
  onRetry: () => void
  onOpen: (booking: Booking) => void
  /** Absent when the user may not book for this person. */
  onBook?: (draft: VisitDraft) => void
}

/** The calendar on a phone (CAL-5): one person's day as a list (mockup "KalendarzTelefon"). */
export function PhoneDay(props: Props) {
  const { date, onDate, people, person, onPerson, schedule, bookings, blocks, state } = props
  const { details, onRetry, onOpen, onBook } = props
  const { t } = useTranslation()
  const touch = useRef<{ x: number; y: number } | null>(null)
  const day = dayjs(date).format('YYYY-MM-DD')
  const [monday] = viewRange(date, 'week')
  const week = Array.from({ length: 7 }, (_, index) => dayjs(monday).add(index, 'day'))
  const chosen = people.find((item) => item.id === person)
  const color = chosen?.color ?? NO_COLOR
  const agenda = person === undefined ? [] : dayAgenda(schedule, bookings, person, day, blocks)
  const label = dayjs(date).format('dd D MMMM')
  const statusText = (status: PhoneStatus) => {
    switch (status.kind) {
      case 'closed':
        return status.name || t('calendar.phone.closed')
      case 'absent':
        return status.absence ? t(`staff.timeOff.kinds.${status.absence}`) : t('calendar.absent')
      case 'shift':
        return t('calendar.phone.shift', { hours: status.hours.join(', ') })
      case 'notWorking':
        return t('calendar.phone.notWorking')
    }
  }
  const status = state === 'ready' ? phoneStatus(schedule, person, day) : null

  const onTouchStart = (event: TouchEvent) => {
    const point = event.touches[0]
    touch.current = { x: point.clientX, y: point.clientY }
  }
  const onTouchEnd = (event: TouchEvent) => {
    const start = touch.current
    const point = event.changedTouches[0]
    touch.current = null
    if (!start) return
    const dx = point.clientX - start.x
    const dy = point.clientY - start.y
    if (Math.abs(dx) > SWIPE_PX && Math.abs(dx) > Math.abs(dy)) {
      onDate(shiftDate(date, 'day', dx < 0 ? 1 : -1))
    }
  }

  return (
    <Stack gap="sm">
      <Group gap={4} justify="space-between" wrap="nowrap">
        {week.map((entry) => {
          const selected = entry.format('YYYY-MM-DD') === day
          return (
            <UnstyledButton
              key={entry.format('YYYY-MM-DD')}
              onClick={() => onDate(entry.toDate())}
              aria-pressed={selected}
              style={{ flex: 1, borderRadius: 8, textAlign: 'center' }}
              bg={selected ? 'brand.7' : undefined}
              c={selected ? 'white' : undefined}
              py={4}
            >
              <Text size="xs" c={selected ? 'white' : 'dimmed'}>
                {entry.format('dd')}
              </Text>
              <Text fw={700}>{entry.format('D')}</Text>
            </UnstyledButton>
          )
        })}
      </Group>

      {people.length > 1 && (
        <ScrollArea scrollbars="x" type="never">
          <Group gap={6} wrap="nowrap">
            {people.map((item) => (
              <Button
                key={item.id}
                size="xs"
                // The row scrolls sideways instead of cutting the names.
                style={{ flex: 'none' }}
                variant={item.id === person ? 'light' : 'default'}
                leftSection={<ColorSwatch color={item.color ?? NO_COLOR} size={10} />}
                aria-pressed={item.id === person}
                onClick={() => onPerson(item.id)}
              >
                {pickerName(item, people)}
              </Button>
            ))}
          </Group>
        </ScrollArea>
      )}

      <Group justify="space-between">
        <Text size="sm" c="dimmed">
          {[label, status && statusText(status)].filter(Boolean).join(' · ')}
        </Text>
        <Button size="compact-xs" variant="subtle" onClick={() => onDate(new Date())}>
          {t('calendar.today')}
        </Button>
      </Group>

      <Stack gap={6} onTouchStart={onTouchStart} onTouchEnd={onTouchEnd} mih={240} pb={72}>
        {state === 'failed' && <LoadFailed onRetry={onRetry} />}
        {state === 'loading' && (
          <Stack gap={6} role="status" aria-label={t('calendar.loading')}>
            {PLACEHOLDER_HEIGHTS.map((height, index) => (
              <Skeleton key={index} height={height} radius="md" />
            ))}
          </Stack>
        )}
        {(state === 'ready' ? agenda : []).map((entry) => {
          if (entry.kind === 'block') {
            const { block } = entry
            return (
              <Group
                key={`block-${block.block}-${block.original_start}`}
                gap="xs"
                wrap="nowrap"
                p="xs"
                style={{
                  background:
                    'repeating-linear-gradient(135deg, var(--mantine-color-gray-1) 0 6px, var(--mantine-color-gray-2) 6px 12px)',
                  border: `1px dashed ${block.color}`,
                  borderRadius: 8,
                }}
              >
                <Text size="sm" fw={700} style={{ flex: 'none' }}>
                  {block.all_day ? t('blocks.allDay') : formatTimeRange(entry.start, entry.end)}
                </Text>
                <Text size="sm">{block.title}</Text>
                {block.rrule && (
                  <IconRepeat size={14} aria-label={t('blocks.repeats')} style={{ flex: 'none' }} />
                )}
              </Group>
            )
          }
          if (entry.kind === 'free') {
            const text = t('calendar.phone.free', { end: formatTime(entry.end) })
            const content = (
              <Group gap="xs" wrap="nowrap">
                <Text size="sm" fw={600} w={44} style={{ flex: 'none' }}>
                  {formatTime(entry.start)}
                </Text>
                <Text size="sm" c="dimmed">
                  {onBook ? `${text} · ${t('calendar.phone.tapToBook')}` : text}
                </Text>
              </Group>
            )
            return onBook ? (
              <UnstyledButton
                key={`free-${entry.start.getTime()}`}
                onClick={() => onBook({ staffMember: person, start: entry.start })}
                p="xs"
                mih={44}
                style={{ border: '1px dashed var(--mantine-color-gray-4)', borderRadius: 8 }}
              >
                {content}
              </UnstyledButton>
            ) : (
              <Box key={`free-${entry.start.getTime()}`} p="xs">
                {content}
              </Box>
            )
          }
          const active = isActive(entry.booking.status)
          const crossed = active ? undefined : 'line-through'
          const client = entry.booking.client_info
          const part = details ? itemPart(entry.booking, entry.item) : null
          // The visit's services in other people's columns, so she sees the whole visit.
          const others = visitItems(entry.booking).filter(
            (other) => other.id !== entry.item.id && other.staff_member !== person,
          )
          return (
            <UnstyledButton key={entry.item.id} onClick={() => onOpen(entry.booking)}>
              <Paper
                p="xs"
                bg={active ? color : 'red.0'}
                style={{
                  borderLeft: `4px solid var(--mantine-color-${statusColor(entry.booking.status)}-6)`,
                  opacity: active ? 1 : 0.75,
                }}
              >
                <Group gap="sm" wrap="nowrap" align="flex-start">
                  <Stack gap={0} w={44} style={{ flex: 'none' }}>
                    <Text size="sm" fw={700}>
                      {formatTime(entry.start)}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {formatTime(entry.end)}
                    </Text>
                  </Stack>
                  <Stack gap={0} miw={0}>
                    <Group gap={6} wrap="nowrap">
                      <Text size="sm" fw={600} td={crossed} truncate>
                        {clientName(client)}
                      </Text>
                      {part && (
                        <Group gap={2} wrap="nowrap" c="dimmed" style={{ flex: 'none' }}>
                          <IconLink size={12} aria-hidden />
                          <Text size="xs" aria-label={t('calendar.part', part)}>
                            {part.index}/{part.count}
                          </Text>
                        </Group>
                      )}
                      {/* The alert has its own line with its text. */}
                      {tileIcons(entry.booking, new Date(), { details })
                        .filter((icon) => icon !== 'alert')
                        .map((icon) => (
                          <VisitIcon key={icon} name={icon} />
                        ))}
                    </Group>
                    <Text size="sm" td={crossed} truncate>
                      {withAddOnNames(entry.item)}
                    </Text>
                    {others.map((other) => {
                      const who = people.find((item) => item.id === other.staff_member)
                      return (
                        <Text key={other.id} size="xs" c="dimmed" td={crossed} truncate>
                          {t('calendar.phone.otherService', {
                            service: withAddOnNames(other),
                            time: formatTime(other.starts_at),
                            person: who ? pickerName(who, people) : '–',
                          })}
                        </Text>
                      )
                    })}
                    {client.alert && (
                      <Group gap={4} wrap="nowrap">
                        <IconAlertTriangle
                          size={14}
                          color="var(--mantine-color-orange-8)"
                          style={{ flex: 'none' }}
                          aria-hidden
                        />
                        <Text size="xs" c="orange.9" truncate>
                          {client.alert}
                        </Text>
                      </Group>
                    )}
                  </Stack>
                </Group>
              </Paper>
            </UnstyledButton>
          )
        })}
        {state === 'ready' && agenda.length === 0 && (
          <Text size="sm" c="dimmed" ta="center" py="xl">
            {t('calendar.phone.empty')}
          </Text>
        )}
      </Stack>

      {onBook && (
        // Below the new visit modal, so it never covers its fields.
        <Affix position={{ bottom: 20, right: 20 }} zIndex={getDefaultZIndex('app')}>
          <ActionIcon
            size="xl"
            radius="xl"
            aria-label={t('calendar.newVisit')}
            onClick={() => onBook({ staffMember: person, day: date })}
          >
            <IconPlus size={16} />
          </ActionIcon>
        </Affix>
      )}
    </Stack>
  )
}
