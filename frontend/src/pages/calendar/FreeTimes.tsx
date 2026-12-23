import { Alert, Button, Group, Loader, Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { StaffMember } from '../../api/generated/model'
import { formatWeekdayDate } from '../../lib/format'
import { staffName } from './calendar'
import { spreadStarts } from './freeStarts'
import type { useFreeStarts } from './useFreeStarts'
import { timeLabel } from './visitForm'

/** A suggested time; the day and the person only when they change. */
export type FreePick = { day?: string; person?: number; start: string }

type Props = {
  day: string
  /** The hour chosen now, "HH:mm". */
  chosen: string | null
  /** The visit has several services, so the times are for all of them. */
  several: boolean
  people: readonly StaffMember[]
  free: ReturnType<typeof useFreeStarts>
  onPick: (pick: FreePick) => void
  /** Missing when the visit cannot go to the waitlist, e.g. it is being moved. */
  onWaitlist?: () => void
}

/** Where the visit fits: the day's free hours, another day or person, or the waitlist. */
export function FreeTimes({ day, chosen, several, people, free, onPick, onWaitlist }: Props) {
  const { t } = useTranslation()
  const find = (id: number) => people.find((item) => item.id === id)
  const { nextDay, others, searching } = free
  const elsewhere = (nextDay !== null || others.length > 0 || searching) && (
    <Group gap={6}>
      <Text size="sm" c="dimmed">
        {t('visit.otherTimes')}
      </Text>
      {searching && <Loader size="xs" />}
      {nextDay && (
        <Button size="compact-sm" variant="default" onClick={() => onPick(nextDay)}>
          {t('visit.nextDay', {
            day: formatWeekdayDate(nextDay.day),
            time: timeLabel(nextDay.start),
          })}
        </Button>
      )}
      {others.map((other) => {
        const found = find(other.person)
        return (
          found && (
            <Button
              key={other.person}
              size="compact-sm"
              variant="default"
              onClick={() => onPick(other)}
            >
              {t('visit.otherPerson', { person: staffName(found), time: timeLabel(other.start) })}
            </Button>
          )
        )
      })}
    </Group>
  )
  if (free.none) {
    const person = free.person === null ? undefined : find(free.person)
    return (
      <Alert color="orange" variant="light" p="xs">
        <Stack gap={6}>
          <Text size="sm">
            {person
              ? t('visit.noStart.person', {
                  person: staffName(person),
                  day: formatWeekdayDate(day),
                })
              : t('visit.noStart.visit', { day: formatWeekdayDate(day) })}{' '}
            {!searching && !nextDay && t('visit.noStart.noDay')}
          </Text>
          {elsewhere}
          {onWaitlist && (
            <Group>
              <Button size="compact-sm" variant="default" onClick={onWaitlist}>
                {t('waitlist.fromVisit')}
              </Button>
            </Group>
          )}
        </Stack>
      </Alert>
    )
  }
  const starts = spreadStarts(free.starts ?? [])
  if (starts.length === 0) return null
  return (
    <Stack gap="xs">
      <Group gap={6}>
        <Text size="sm" c="dimmed">
          {t(several ? 'visit.freeTimesVisit' : 'visit.freeTimes')}
        </Text>
        {starts.map((start) => (
          <Button
            key={start}
            size="compact-sm"
            variant={start === chosen ? 'filled' : 'default'}
            aria-pressed={start === chosen}
            onClick={() => onPick({ start })}
          >
            {timeLabel(start)}
          </Button>
        ))}
      </Group>
      {elsewhere}
    </Stack>
  )
}
