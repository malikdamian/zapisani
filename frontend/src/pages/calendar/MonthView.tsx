import {
  Alert,
  Box,
  Button,
  Center,
  Group,
  Loader,
  Paper,
  Stack,
  Text,
  UnstyledButton,
} from '@mantine/core'
import { keepPreviousData } from '@tanstack/react-query'
import dayjs from 'dayjs'
import type { CSSProperties } from 'react'
import { useTranslation } from 'react-i18next'

import { useBookingsMonthList } from '../../api/generated/bookings/bookings'
import type { MonthDay, StaffMember, TimeOffKindEnum } from '../../api/generated/model'
import {
  formatDuration,
  formatLongDay,
  formatTimeRange,
  formatWeekdayShort,
} from '../../lib/format'
import { toCalendarTime, viewRange } from './calendar'
import { type MonthLine, monthLines, monthTag } from './month'
import classes from './MonthView.module.css'
import { useFillHeight } from './useFillHeight'

const NO_COLOR = '#E9ECEF'
const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6]

type Props = {
  /** Any day of the month shown. */
  date: Date
  people: readonly StaffMember[]
  /** One person, or null for everyone. */
  person: number | null
  onOpenDay: (day: string) => void
}

/** The month overview (CAL-12, mockup "Miesiac"): who works each day, no single visits. */
export function MonthView({ date, people, person, onOpenDay }: Props) {
  const { t } = useTranslation()
  const { ref, height } = useFillHeight()
  const [start, end] = viewRange(date, 'month')
  const month = useBookingsMonthList(
    { start, end },
    { query: { placeholderData: keepPreviousData } },
  )
  const shown = dayjs(date).format('YYYY-MM')
  const today = dayjs(toCalendarTime(new Date())).format('YYYY-MM-DD')

  if (month.isError) {
    return (
      <Alert color="red">
        <Group justify="space-between">
          {t('calendar.monthView.loadFailed')}
          <Button variant="white" color="red" size="xs" onClick={() => void month.refetch()}>
            {t('common.retry')}
          </Button>
        </Group>
      </Alert>
    )
  }
  if (month.isPending) {
    return (
      <Center h={400}>
        <Loader />
      </Center>
    )
  }
  return (
    <Stack ref={ref} h={height} gap="xs">
      <Paper withBorder className={classes.month}>
        <div className={classes.weekdays}>
          {WEEKDAYS.map((weekday) => (
            <Text key={weekday} size="xs" c="dimmed" className={classes.weekday}>
              {formatWeekdayShort(weekday)}
            </Text>
          ))}
        </div>
        <div className={classes.grid}>
          {month.data.map((day) =>
            day.date.startsWith(shown) ? (
              <DayCell
                key={day.date}
                day={day}
                today={day.date === today}
                lines={monthLines(day, people, person)}
                onOpen={() => onOpenDay(day.date)}
              />
            ) : (
              <Box key={day.date} className={`${classes.cell} ${classes.outside}`}>
                <Text size="sm" fw={700} c="dimmed">
                  {dayjs(day.date).date()}
                </Text>
              </Box>
            ),
          )}
        </div>
      </Paper>
      <Text size="xs" c="dimmed">
        {t('calendar.monthView.hint')}
      </Text>
    </Stack>
  )
}

type CellProps = {
  day: MonthDay
  today: boolean
  lines: MonthLine[]
  onOpen: () => void
}

function DayCell({ day, today, lines, onOpen }: CellProps) {
  const { t } = useTranslation()
  const tag = monthTag(day)
  const absence = (kind: TimeOffKindEnum | null) =>
    (kind ? t(`staff.timeOff.kinds.${kind}`) : t('calendar.absent')).toLocaleLowerCase('pl')
  const text = (line: MonthLine) => {
    switch (line.kind) {
      case 'visits':
        return line.person.first_name
      case 'absent':
        return t('calendar.monthView.absence', {
          name: line.person.first_name,
          absence: absence(line.absence),
        })
      case 'hours':
        return line.hours
      case 'summary':
        return t('calendar.monthView.summary', {
          visits: t('calendar.visitCount', { count: line.visits }),
          free: line.free
            ? t('calendar.monthView.free', { time: formatDuration(line.free) })
            : t('calendar.monthView.noFree'),
        })
    }
  }
  const className = [classes.cell, tag.closed && classes.closed, today && classes.today]
    .filter(Boolean)
    .join(' ')

  return (
    <UnstyledButton
      className={className}
      onClick={onOpen}
      aria-label={t('calendar.monthView.open', { day: formatLongDay(day.date) })}
    >
      <Group justify="space-between" gap={4} wrap="nowrap">
        <Text size="sm" fw={700} c={today ? 'brand.7' : undefined}>
          {dayjs(day.date).date()}
        </Text>
        {tag.closed && (
          <Text size="xs" c="orange.9" truncate>
            {tag.name ?? t('calendar.monthView.closed')}
          </Text>
        )}
      </Group>
      {day.blocks.map((block) => (
        <div
          key={`${block.title}-${block.starts_at}`}
          className={classes.block}
          style={{ '--block-color': block.color } as CSSProperties}
        >
          {block.all_day
            ? block.title
            : `${block.title} ${formatTimeRange(block.starts_at, block.ends_at)}`}
        </div>
      ))}
      {lines.map((line, index) => (
        <Group key={index} gap={5} wrap="nowrap">
          <span
            className={classes.dot}
            style={{
              backgroundColor:
                line.kind === 'summary' ? 'transparent' : (line.person.color ?? NO_COLOR),
            }}
          />
          <Text size="xs" truncate>
            {text(line)}
          </Text>
          {/* Apart from the name, so a long one never hides it. */}
          {line.kind === 'visits' && (
            <Text size="xs" fw={600} style={{ flex: 'none' }}>
              {line.visits}
            </Text>
          )}
        </Group>
      ))}
    </UnstyledButton>
  )
}
