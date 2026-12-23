import { Alert, Button, Group, Loader, Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { StaffMember } from '../../api/generated/model'
import { formatWeekdayDate } from '../../lib/format'
import { staffName } from './calendar'
import type { useFreeStarts } from './useFreeStarts'
import { timeLabel } from './visitForm'

type Props = {
  day: string
  people: readonly StaffMember[]
  free: ReturnType<typeof useFreeStarts>
  onDay: (day: string) => void
  onPerson: (person: number) => void
  /** Missing when the visit cannot go to the waitlist, e.g. it is being moved. */
  onWaitlist?: () => void
}

/** The day has no free start for the visit: another day, another person or the waitlist. */
export function NoFreeStart({ day, people, free, onDay, onPerson, onWaitlist }: Props) {
  const { t } = useTranslation()
  const find = (id: number) => people.find((item) => item.id === id)
  const person = free.person === null ? undefined : find(free.person)
  const { nextDay } = free
  return (
    <Alert color="orange" variant="light" p="xs">
      <Stack gap={6}>
        <Text size="sm">
          {person
            ? t('visit.noStart.person', { person: staffName(person), day: formatWeekdayDate(day) })
            : t('visit.noStart.visit', { day: formatWeekdayDate(day) })}{' '}
          {!free.searching && !nextDay && t('visit.noStart.noDay')}
        </Text>
        <Group gap={6}>
          {free.searching && <Loader size="xs" />}
          {nextDay && (
            <Button size="compact-sm" variant="default" onClick={() => onDay(nextDay.day)}>
              {t('visit.noStart.nextDay', {
                day: formatWeekdayDate(nextDay.day),
                time: timeLabel(nextDay.start),
              })}
            </Button>
          )}
          {free.others.map((other) => {
            const found = find(other.person)
            return (
              found && (
                <Button
                  key={other.person}
                  size="compact-sm"
                  variant="default"
                  onClick={() => onPerson(other.person)}
                >
                  {t('visit.noStart.other', {
                    person: staffName(found),
                    time: timeLabel(other.start),
                  })}
                </Button>
              )
            )
          })}
          {onWaitlist && (
            <Button size="compact-sm" variant="default" onClick={onWaitlist}>
              {t('waitlist.fromVisit')}
            </Button>
          )}
        </Group>
      </Stack>
    </Alert>
  )
}
