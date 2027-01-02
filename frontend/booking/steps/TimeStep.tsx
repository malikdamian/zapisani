import {
  ActionIcon,
  Anchor,
  Box,
  Button,
  Group,
  Paper,
  Skeleton,
  Stack,
  Text,
  UnstyledButton,
} from '@mantine/core'

import { IconChevronLeft, IconChevronRight, IconUsers } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { Navigate, useLocation } from 'react-router'

import {
  formatDayHeading,
  formatPhone,
  formatWeek,
  formatWeekdayDay,
  formatWeekdayShort,
  today,
} from '../../src/lib/format'
import { getOnlinePhotoRetrieveUrl, useOnlineTimesRetrieve } from '../api/generated/endpoints'
import { chosenServices, peopleFor } from '../choice'
import { type RefusedHour, useStepCounter } from '../client'
import { Face } from '../components/Face'
import { LoadError } from '../components/Message'
import { Notice } from '../components/Notice'
import { StepPage } from '../components/StepPage'
import classes from '../page.module.css'
import { phoneLink, useChoice, useSalon, useStepLink } from '../salon'
import { addDays, firstFreeDay, mondayOf, partsOfDay, weekDays } from '../times'

const FACES = ['#f1d9c9', '#d5e3d8', '#dcd9ec', '#f3e3b8', '#cfe3ec', '#f0d3dc']

export function TimeStep() {
  const { t } = useTranslation()
  const { slug, salon, reload } = useSalon()
  const refused = (useLocation().state as { refusedHour?: RefusedHour } | null)?.refusedHour
  const [choice, change] = useChoice()
  const link = useStepLink()
  const counter = useStepCounter(2)
  const people = peopleFor(salon, chosenServices(salon, choice))
  const anyone = { id: null, name: t('time.anyone'), photo_version: '' }
  const hasServices = choice.services.length > 0

  // Who is free first, and which days can be booked at all.
  const window = useOnlineTimesRetrieve(
    slug,
    { services: choice.services, days: 1 },
    { query: { enabled: hasServices } },
  )
  const firstFree = window.data ? firstFreeDay(window.data.people, choice.person) : null
  const wanted = mondayOf(
    choice.week ?? choice.day ?? firstFree ?? window.data?.first_date ?? today(),
  )
  const [firstWeek, lastWeek] = window.data
    ? [mondayOf(window.data.first_date), mondayOf(window.data.last_date)]
    : [wanted, wanted]
  // An old address may point outside the days that can be booked.
  const monday = wanted < firstWeek ? firstWeek : wanted > lastWeek ? lastWeek : wanted
  const week = useOnlineTimesRetrieve(
    slug,
    {
      services: choice.services,
      date: monday,
      days: 7,
      ...(choice.person === null ? {} : { person: choice.person }),
    },
    { query: { enabled: hasServices && window.isSuccess } },
  )

  if (!hasServices) return <Navigate to={link('services')} replace />

  const failed = (!window.data && window.error) || (!week.data && week.error)
  const days = weekDays(monday, week.data?.days ?? [])
  const day =
    days.find(({ date, times }) => date === choice.day && times.length > 0) ??
    days.find(({ times }) => times.length > 0)
  const parts = partsOfDay(day?.times ?? [])
  const isFree =
    day?.date === choice.day && parts.some(({ hours }) => hours.includes(choice.time ?? ''))
  const sunday = addDays(monday, 6)

  return (
    <StepPage
      title={t('time.title')}
      hideTime={!isFree}
      back={{ step: 'services', label: counter }}
      next={{
        step: 'details',
        label: isFree ? t('time.next') : t('time.choose'),
        disabled: !isFree,
      }}
    >
      {refused && (
        <Notice color="orange">
          <strong>{t(`time.refused.${refused.reason}`, { time: refused.time })}</strong>{' '}
          {t('time.refused.chooseAnother')}
        </Notice>
      )}
      {failed ? (
        <LoadError
          error={failed}
          onRetry={() => {
            reload()
            void window.refetch()
            if (window.isSuccess) void week.refetch()
          }}
        />
      ) : (
        <>
          {people.length > 1 && (
            <Box className={classes.people} role="group" aria-label={t('time.person')}>
              {[anyone, ...people].map(({ id, name, photo_version }, index) => {
                const first = window.data && firstFreeDay(window.data.people, id)
                return (
                  <UnstyledButton
                    key={id}
                    className={classes.person}
                    aria-pressed={choice.person === id}
                    onClick={() => change({ person: id, week: null, day: null, time: null })}
                  >
                    <Face
                      color={id === null ? '#efebe9' : FACES[(index - 1) % FACES.length]}
                      photo={
                        id !== null && photo_version
                          ? `${getOnlinePhotoRetrieveUrl(slug, id)}?v=${photo_version}`
                          : undefined
                      }
                    >
                      {id === null ? <IconUsers size={24} /> : name.charAt(0)}
                    </Face>
                    <Text fw={600} fz={15} lh={1.2}>
                      {name}
                    </Text>
                    <Text fz={13} c="dimmed" mih={20}>
                      {window.data &&
                        (first
                          ? t('time.from', { day: formatWeekdayDay(first) })
                          : t('time.noTimes'))}
                    </Text>
                  </UnstyledButton>
                )
              })}
            </Box>
          )}
          <Stack gap={6}>
            <Group justify="space-between" wrap="nowrap">
              <Text fw={700} aria-live="polite">
                {formatWeek(monday, sunday)}
              </Text>
              <Group gap={4} wrap="nowrap">
                {(
                  [
                    ['previousWeek', -7, monday <= firstWeek, IconChevronLeft],
                    ['nextWeek', 7, monday >= lastWeek, IconChevronRight],
                  ] as const
                ).map(([label, step, disabled, Icon]) => (
                  <ActionIcon
                    key={label}
                    variant="transparent"
                    c={disabled ? undefined : 'black'}
                    size={44}
                    aria-label={t(`time.${label}`)}
                    disabled={disabled}
                    onClick={() => change({ week: addDays(monday, step), day: null, time: null })}
                  >
                    <Icon size={22} />
                  </ActionIcon>
                ))}
              </Group>
            </Group>
            {week.data ? (
              <Box className={classes.days} role="group" aria-label={t('time.days')}>
                {days.map(({ date, times }, weekday) => {
                  const name = formatDayHeading(date, today())
                  return (
                    <UnstyledButton
                      key={date}
                      className={classes.day}
                      aria-pressed={date === day?.date}
                      aria-label={times.length ? name : t('time.dayWithout', { day: name })}
                      disabled={times.length === 0}
                      onClick={() => change({ week: monday, day: date, time: null })}
                    >
                      <span style={{ fontSize: 13 }}>
                        {formatWeekdayShort(weekday).toLocaleLowerCase('pl')}
                      </span>
                      <strong style={{ fontSize: 19 }}>{Number(date.slice(-2))}</strong>
                    </UnstyledButton>
                  )
                })}
              </Box>
            ) : (
              <Skeleton h={62} radius={12} />
            )}
          </Stack>
          {!week.data && <Skeleton h={120} radius="md" aria-label={t('loading')} />}
          {day &&
            parts.map(({ part, hours }) => (
              <Stack key={part} gap={8} role="group" aria-label={t(`time.${part}`)}>
                <Text size="sm" c="dimmed">
                  {t(`time.${part}`)}
                </Text>
                <Box className={classes.hours}>
                  {hours.map((hour) => (
                    <UnstyledButton
                      key={hour}
                      className={classes.hour}
                      aria-pressed={isFree && hour === choice.time}
                      onClick={() => change({ week: monday, day: day.date, time: hour })}
                    >
                      {hour}
                    </UnstyledButton>
                  ))}
                </Box>
              </Stack>
            ))}
          {week.data && !day && (
            <Paper withBorder p="md" radius={16} role="status">
              <Text fw={700}>{firstFree ? t('time.noneInWeek') : t('time.none')}</Text>
              {firstFree && (
                <Button
                  variant="light"
                  mih={44}
                  my={8}
                  onClick={() => change({ week: null, day: firstFree, time: null })}
                >
                  {t('time.showFirst', { day: formatWeekdayDay(firstFree) })}
                </Button>
              )}
              {salon.phone && (
                <Text c="dimmed">
                  {t('time.call')}{' '}
                  <Anchor href={phoneLink(salon.phone)} fw={600}>
                    {formatPhone(salon.phone)}
                  </Anchor>
                </Text>
              )}
            </Paper>
          )}
        </>
      )}
    </StepPage>
  )
}
