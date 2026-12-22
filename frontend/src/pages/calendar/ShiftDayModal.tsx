import { ActionIcon, Alert, Button, Center, Group, Loader, Modal, Stack, Text } from '@mantine/core'
import { TimePicker } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { IconPlus, IconX } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError, apiErrorMessages } from '../../api/client'
import {
  useSchedulingShiftsChangesCreate,
  useSchedulingShiftsList,
} from '../../api/generated/scheduling/scheduling'
import type { ShiftCellRequest, StaffMember } from '../../api/generated/model'
import { formatDayOfMonth } from '../../lib/format'
import { staffName } from './calendar'
import { cellErrors } from '../staff/schedule/schedule'

export type ShiftTarget = { person: StaffMember; day: string }

type Hours = { start: string; end: string }

/** One day's shift of one person, changed without leaving the calendar (FIX-6). */
export function ShiftDayModal({
  target,
  onClose,
}: {
  target: ShiftTarget | null
  onClose: () => void
}) {
  const { t } = useTranslation()
  return (
    <Modal
      opened={target !== null}
      onClose={onClose}
      title={
        target
          ? t('calendar.shift.title', {
              name: staffName(target.person),
              date: formatDayOfMonth(target.day),
            })
          : ''
      }
    >
      {target && (
        <ShiftDayForm key={`${target.person.id}-${target.day}`} {...target} onDone={onClose} />
      )}
    </Modal>
  )
}

function ShiftDayForm({ person, day, onDone }: ShiftTarget & { onDone: () => void }) {
  const month = day.slice(0, 7)
  const shifts = useSchedulingShiftsList({ month })
  if (shifts.isPending) {
    return (
      <Center p="lg">
        <Loader size="sm" />
      </Center>
    )
  }
  const current = (shifts.data ?? [])
    .filter((shift) => shift.staff_member === person.id && shift.date === day)
    .map((shift) => ({ start: shift.start_time.slice(0, 5), end: shift.end_time.slice(0, 5) }))
  return <HoursForm person={person} day={day} initial={current} onDone={onDone} />
}

function HoursForm({
  person,
  day,
  initial,
  onDone,
}: ShiftTarget & { initial: Hours[]; onDone: () => void }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const [rows, setRows] = useState<Hours[]>(initial.length ? initial : [{ start: '', end: '' }])
  const [error, setError] = useState<string>()
  const save = useSchedulingShiftsChangesCreate({
    mutation: { meta: { errorHandledInline: true } },
  })
  const filled = rows.filter((row) => row.start || row.end)
  const valid = filled.every((row) => row.start && row.end && row.start < row.end)
  const change = (index: number, changes: Partial<Hours>) =>
    setRows(rows.map((row, at) => (at === index ? { ...row, ...changes } : row)))

  const submit = () => {
    const cell: ShiftCellRequest = {
      staff_member: person.id,
      date: day,
      shifts: filled.map((row) => ({ start_time: row.start, end_time: row.end })),
    }
    setError(undefined)
    save.mutate(
      { data: { month: day.slice(0, 7), cells: [cell] } },
      {
        onSuccess: () => {
          notifications.show({ color: 'green', message: t('staff.schedule.saved') })
          // The columns, the free starts and the booking warnings all read the schedule.
          void queryClient.invalidateQueries({
            predicate: (query) => {
              const key = String(query.queryKey[0])
              return key.startsWith('/api/scheduling/') || key.startsWith('/api/bookings/')
            },
          })
          onDone()
        },
        onError: (problem) => {
          const lines =
            problem instanceof ApiError ? cellErrors(problem.data, [cell], () => '') : []
          setError(
            lines.length
              ? lines.map((line) => line.replace(/^: /, '')).join(' ')
              : (apiErrorMessages(problem).message ?? t('errors.generic')),
          )
        },
      },
    )
  }

  return (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        {t('calendar.shift.hint')}
      </Text>
      {rows.map((row, index) => (
        <Group key={index} gap="xs" wrap="nowrap" align="center">
          <TimePicker
            value={row.start}
            onChange={(value) => change(index, { start: value })}
            aria-label={t('staff.schedule.start')}
          />
          <Text size="sm">{t('salon.hours.separator')}</Text>
          <TimePicker
            value={row.end}
            onChange={(value) => change(index, { end: value })}
            aria-label={t('staff.schedule.end')}
          />
          <ActionIcon
            variant="subtle"
            color="gray"
            aria-label={t('calendar.shift.remove', { index: index + 1 })}
            onClick={() => setRows(rows.filter((_row, at) => at !== index))}
          >
            <IconX size={16} />
          </ActionIcon>
        </Group>
      ))}
      {filled.length === 0 && (
        <Text size="sm" c="orange.8">
          {t('calendar.shift.none')}
        </Text>
      )}
      {!valid && (
        <Text size="sm" c="red">
          {t('calendar.shift.invalid')}
        </Text>
      )}
      <Group>
        <Button
          variant="subtle"
          size="xs"
          leftSection={<IconPlus size={16} />}
          onClick={() => setRows([...rows, { start: '', end: '' }])}
        >
          {t('calendar.shift.add')}
        </Button>
      </Group>
      {error && <Alert color="red">{error}</Alert>}
      <Group justify="flex-end">
        <Button variant="default" onClick={onDone}>
          {t('common.cancel')}
        </Button>
        <Button onClick={submit} disabled={!valid} loading={save.isPending}>
          {t('calendar.shift.save')}
        </Button>
      </Group>
    </Stack>
  )
}
