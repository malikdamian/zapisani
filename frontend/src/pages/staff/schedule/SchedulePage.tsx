import {
  ActionIcon,
  Alert,
  Box,
  Button,
  Group,
  List,
  Loader,
  Menu,
  Stack,
  Text,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconChevronLeft, IconChevronRight, IconCopy } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'

import { ApiError, apiErrorMessages } from '../../../api/client'
import type { CopyReport, ShiftCellRequest } from '../../../api/generated/model'
import {
  getSchedulingShiftsListQueryKey,
  useSchedulingClosedDaysList,
  useSchedulingOpeningHoursList,
  useSchedulingShiftsChangesCreate,
  useSchedulingShiftsCopyMonthCreate,
  useSchedulingShiftsCopyWeekCreate,
  useSchedulingShiftsList,
  useSchedulingTimeOffAbsencesList,
} from '../../../api/generated/scheduling/scheduling'
import { useStaffMembersList } from '../../../api/generated/staff/staff'
import { useCurrentUser } from '../../../auth/useMe'
import { formatDayOfMonth, formatDayRange, formatMonth } from '../../../lib/format'
import { daysOffByCell } from '../timeOff/timeOff'
import { PersonMonth } from './PersonMonth'
import { ScheduleGrid } from './ScheduleGrid'
import {
  addMonths,
  byCell,
  canEdit,
  cellKey,
  cellErrors,
  chosenPerson,
  fullName,
  minutesByPerson,
  monthDays,
  monthOpening,
  peopleByDay,
  presets,
  scheduledPeople,
  seesAllSchedules,
  weeksOfMonth,
} from './schedule'

/** Pracownicy i grafik > Grafik: the month's shifts of everyone. */
export function SchedulePage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const queryClient = useQueryClient()
  const [month, setMonth] = useState(() => dayjs().format('YYYY-MM'))
  const [errors, setErrors] = useState<string[]>([])
  const [params, setParams] = useSearchParams()
  const choosePerson = (person: number) => setParams({ person: String(person) }, { replace: true })
  const people = useStaffMembersList()
  const hours = useSchedulingOpeningHoursList()
  const closedDays = useSchedulingClosedDaysList()
  const shifts = useSchedulingShiftsList({ month })
  const shiftsKey = getSchedulingShiftsListQueryKey({ month })
  const absences = useSchedulingTimeOffAbsencesList({ month })

  const days = useMemo(() => monthDays(month), [month])
  const opening = useMemo(
    () => monthOpening(days, hours.data ?? [], closedDays.data ?? []),
    [days, hours.data, closedDays.data],
  )
  const monthShifts = shifts.data ?? []
  const daysOff = useMemo(() => daysOffByCell(absences.data ?? [], days), [absences.data, days])
  // Shifts on approved time off stay planned but are not worked.
  const worked = monthShifts.filter(
    (shift) => !daysOff.has(cellKey(shift.staff_member, shift.date)),
  )
  const shown = scheduledPeople(me, people.data ?? [], monthShifts)
  const names = new Map(shown.map((person) => [person.id, fullName(person)]))
  const canPlan =
    me.permissions.includes('edit_all_schedules') ||
    (me.permissions.includes('edit_own_schedule') && me.staff_member !== null)

  const changes = useSchedulingShiftsChangesCreate({
    mutation: { meta: { errorHandledInline: true } },
  })
  const save = (cells: ShiftCellRequest[], onDone: () => void) => {
    if (!cells.length) return
    setErrors([])
    changes.mutate(
      { data: { month, cells } },
      {
        onSuccess: (saved) => {
          queryClient.setQueryData(shiftsKey, saved)
          notifications.show({ color: 'green', message: t('staff.schedule.saved') })
          onDone()
        },
        onError: (error) => {
          const lines =
            error instanceof ApiError
              ? cellErrors(error.data, cells, (cell) =>
                  t('staff.schedule.errorAt', {
                    name: names.get(cell.staff_member) ?? '',
                    date: formatDayOfMonth(cell.date),
                  }),
                )
              : []
          setErrors(lines.length ? lines : [apiErrorMessages(error).message ?? t('errors.generic')])
        },
      },
    )
  }
  const copied = (report: CopyReport) => {
    notifications.show({
      color: 'green',
      message: t('staff.schedule.copied', { copied: report.copied, skipped: report.skipped }),
    })
    void queryClient.invalidateQueries({ queryKey: shiftsKey })
  }
  const copyWeek = useSchedulingShiftsCopyWeekCreate({ mutation: { onSuccess: copied } })
  const copyMonth = useSchedulingShiftsCopyMonthCreate({ mutation: { onSuccess: copied } })

  const failed = [people, hours, closedDays, shifts, absences].some((query) => query.isError)
  const loading = [people, hours, closedDays, shifts, absences].some((query) => query.isPending)
  const view = {
    days,
    people: shown,
    opening,
    cells: byCell(monthShifts),
    daysOff,
    totals: minutesByPerson(worked),
    presets: presets(monthShifts),
    canEdit: (person: Parameters<typeof canEdit>[1]) => canEdit(me, person),
    save,
    saving: changes.isPending,
  }

  return (
    <Stack>
      <Group justify="space-between">
        <Group gap="xs">
          <ActionIcon
            variant="default"
            aria-label={t('staff.schedule.previousMonth')}
            onClick={() => setMonth(addMonths(month, -1))}
          >
            <IconChevronLeft size={16} />
          </ActionIcon>
          <Text fw={600} miw={140} ta="center" tt="capitalize">
            {formatMonth(month)}
          </Text>
          <ActionIcon
            variant="default"
            aria-label={t('staff.schedule.nextMonth')}
            onClick={() => setMonth(addMonths(month, 1))}
          >
            <IconChevronRight size={16} />
          </ActionIcon>
        </Group>
        {canPlan && (
          <Group gap="xs">
            <Menu position="bottom-end" withinPortal>
              <Menu.Target>
                <Button
                  variant="default"
                  leftSection={<IconCopy size={16} />}
                  loading={copyWeek.isPending}
                >
                  {t('staff.schedule.copyWeek')}
                </Button>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Label>{t('staff.schedule.copyWeekHint')}</Menu.Label>
                {weeksOfMonth(month).map((week) => (
                  <Menu.Item
                    key={week}
                    onClick={() => copyWeek.mutate({ data: { month, week_start: week } })}
                  >
                    {formatDayRange(week, dayjs(week).add(6, 'day').format('YYYY-MM-DD'))}
                  </Menu.Item>
                ))}
              </Menu.Dropdown>
            </Menu>
            <Button
              variant="default"
              leftSection={<IconCopy size={16} />}
              loading={copyMonth.isPending}
              onClick={() => copyMonth.mutate({ data: { month } })}
            >
              {t('staff.schedule.copyMonth')}
            </Button>
          </Group>
        )}
      </Group>

      {errors.length > 0 && (
        <Alert
          color="red"
          title={t('staff.schedule.notSaved')}
          withCloseButton
          onClose={() => setErrors([])}
        >
          <List size="sm">
            {errors.map((error) => (
              <List.Item key={error}>{error}</List.Item>
            ))}
          </List>
        </Alert>
      )}

      {failed ? (
        <Alert color="red">
          <Group justify="space-between">
            {t('staff.schedule.loadFailed')}
            <Button
              variant="white"
              color="red"
              size="xs"
              onClick={() => {
                for (const query of [people, hours, closedDays, shifts, absences])
                  void query.refetch()
              }}
            >
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      ) : loading ? (
        <Loader size="sm" />
      ) : !seesAllSchedules(me) && me.staff_member === null ? (
        <Text c="dimmed">{t('staff.schedule.noOwnPerson')}</Text>
      ) : (
        <>
          {canPlan && (
            <Text size="sm" c="dimmed" visibleFrom="sm">
              {t('staff.schedule.hint')}
            </Text>
          )}
          {/* A new month starts with nothing selected. */}
          <Box visibleFrom="sm" key={`grid-${month}`}>
            <ScheduleGrid
              {...view}
              onPerson={choosePerson}
              perDay={seesAllSchedules(me) ? peopleByDay(worked) : undefined}
            />
          </Box>
          <Box hiddenFrom="sm">
            <PersonMonth
              {...view}
              key={month}
              chosen={chosenPerson(params) ?? me.staff_member}
              onChoose={choosePerson}
            />
          </Box>
        </>
      )}
    </Stack>
  )
}
