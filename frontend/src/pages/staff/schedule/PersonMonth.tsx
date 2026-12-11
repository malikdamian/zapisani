import { Button, Group, Modal, Select, Stack, Text, UnstyledButton } from '@mantine/core'
import { TimeInput } from '@mantine/dates'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { StaffMember } from '../../../api/generated/model'
import { formatDuration, formatLongDay, formatShortDay } from '../../../lib/format'
import { type ScheduleViewProps } from './ScheduleGrid'
import { cellKey, changeCells, type Fill, fullName, shiftLabel, shortTime } from './schedule'

/** On a phone: one person's month as a list of days, by default the user's own ("Mój grafik"). */
export function PersonMonth(props: ScheduleViewProps & { ownPerson: number | null }) {
  const { days, people, opening, cells, daysOff, totals, canEdit, ownPerson } = props
  const { t } = useTranslation()
  const [chosen, setChosen] = useState<number | null>(ownPerson)
  const [editing, setEditing] = useState<string>()
  const person = people.find((item) => item.id === chosen) ?? people[0]

  if (!person) return <Text c="dimmed">{t('staff.schedule.noPeople')}</Text>
  const editable = canEdit(person)

  return (
    <Stack gap="xs">
      <Select
        label={
          person.id === ownPerson ? t('staff.schedule.mySchedule') : t('staff.schedule.person')
        }
        data={people.map((item) => ({ value: String(item.id), label: fullName(item) }))}
        value={String(person.id)}
        onChange={(value) => value && setChosen(Number(value))}
        allowDeselect={false}
      />
      <Text size="sm" c="dimmed">
        {t('staff.schedule.monthTotal', { hours: formatDuration(totals.get(person.id) ?? 0) })}
      </Text>
      <Stack gap={0}>
        {days.map((day) => {
          const open = opening.get(day.date)
          const shifts = cells.get(cellKey(person.id, day.date)) ?? []
          const off = daysOff.has(cellKey(person.id, day.date))
          const kind = daysOff.get(cellKey(person.id, day.date)) ?? null
          const text = !open
            ? t('staff.schedule.closed')
            : off
              ? kind
                ? t(`staff.timeOff.kinds.${kind}`)
                : t('staff.timeOff.absent')
              : shifts.length
                ? shifts.map((shift) => shiftLabel(shift.start_time, shift.end_time)).join(', ')
                : t('staff.schedule.free')
          return (
            <UnstyledButton
              key={day.date}
              disabled={!editable || !open}
              onClick={() => setEditing(day.date)}
              py="xs"
              style={{ borderBottom: '1px solid var(--mantine-color-default-border)' }}
            >
              <Group justify="space-between">
                <Text size="sm" c={open ? undefined : 'dimmed'}>
                  {formatShortDay(day.date)}
                </Text>
                <Text
                  size="sm"
                  fw={shifts.length || off ? 500 : undefined}
                  c={shifts.length || off ? undefined : 'dimmed'}
                >
                  {text}
                </Text>
              </Group>
            </UnstyledButton>
          )
        })}
      </Stack>
      <Modal
        opened={editing !== undefined}
        onClose={() => setEditing(undefined)}
        title={editing && `${fullName(person)}, ${formatLongDay(editing)}`}
      >
        {editing && (
          <DayForm
            key={editing}
            {...props}
            person={person}
            date={editing}
            onDone={() => setEditing(undefined)}
          />
        )}
      </Modal>
    </Stack>
  )
}

function DayForm({
  person,
  date,
  opening,
  cells,
  presets,
  save,
  saving,
  onDone,
}: ScheduleViewProps & { person: StaffMember; date: string; onDone: () => void }) {
  const { t } = useTranslation()
  const first = cells.get(cellKey(person.id, date))?.[0]
  const [start, setStart] = useState(first ? shortTime(first.start_time) : '')
  const [end, setEnd] = useState(first ? shortTime(first.end_time) : '')
  const apply = (fill: Fill) =>
    save(changeCells([{ person: person.id, date }], fill, opening), onDone)

  return (
    <Stack>
      <Group gap="xs">
        <Button size="xs" variant="light" onClick={() => apply({ kind: 'openingHours' })}>
          {t('staff.schedule.openingHours')}
        </Button>
        {presets.map((preset) => (
          <Button
            key={`${preset.start}-${preset.end}`}
            size="xs"
            variant="light"
            onClick={() => apply({ kind: 'times', ...preset })}
          >
            {shiftLabel(preset.start, preset.end)}
          </Button>
        ))}
      </Group>
      <Group grow>
        <TimeInput
          label={t('staff.schedule.start')}
          value={start}
          onChange={(event) => setStart(event.currentTarget.value)}
        />
        <TimeInput
          label={t('staff.schedule.end')}
          value={end}
          onChange={(event) => setEnd(event.currentTarget.value)}
        />
      </Group>
      <Group justify="space-between">
        <Button variant="light" color="red" onClick={() => apply({ kind: 'clear' })}>
          {t('staff.schedule.dayOff')}
        </Button>
        <Button
          loading={saving}
          disabled={!start || !end || start >= end}
          onClick={() => apply({ kind: 'times', start, end })}
        >
          {t('common.save')}
        </Button>
      </Group>
    </Stack>
  )
}
