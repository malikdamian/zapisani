import { Button, Checkbox, Group, Modal, Select, Stack, Text, UnstyledButton } from '@mantine/core'
import { TimePicker } from '@mantine/dates'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { StaffMember } from '../../../api/generated/model'
import { formatDuration, formatLongDay, formatShortDay } from '../../../lib/format'
import { type ScheduleViewProps, SelectionActions } from './ScheduleGrid'
import {
  cellKey,
  changeCells,
  type Fill,
  fullName,
  shiftLabel,
  shortTime,
  withCells,
} from './schedule'

type Props = ScheduleViewProps & {
  chosen: number | null
  onChoose: (person: number) => void
}

/** On a phone: one person's month as a list of days. A tap opens a day; with "Zaznacz dni" it
 * selects days, which get hours or are cleared together (UXR-7). */
export function PersonMonth(props: Props) {
  const { days, people, opening, cells, daysOff, totals, canEdit, chosen, onChoose } = props
  const { t } = useTranslation()
  const [editing, setEditing] = useState<string>()
  // The selected dates; undefined while a tap opens a day.
  const [selected, setSelected] = useState<ReadonlySet<string>>()
  const person = people.find((item) => item.id === chosen) ?? people[0]

  if (!person) return <Text c="dimmed">{t('staff.schedule.noPeople')}</Text>
  const editable = canEdit(person)
  const stopSelecting = () => setSelected(undefined)
  const toggle = (date: string) =>
    setSelected((current) => current && withCells(current, [date], !current.has(date)))

  return (
    <Stack gap="xs">
      {people.length > 1 && (
        <Select
          label={t('staff.schedule.person')}
          data={people.map((item) => ({ value: String(item.id), label: fullName(item) }))}
          value={String(person.id)}
          onChange={(value) => {
            if (!value) return
            stopSelecting()
            onChoose(Number(value))
          }}
          allowDeselect={false}
        />
      )}
      <Group justify="space-between">
        <Text size="sm" c="dimmed">
          {t('staff.schedule.monthTotal', { hours: formatDuration(totals.get(person.id) ?? 0) })}
        </Text>
        {editable && (
          <Button
            size="xs"
            variant="default"
            onClick={() => (selected ? stopSelecting() : setSelected(new Set()))}
          >
            {t(selected ? 'common.cancel' : 'staff.schedule.selectDays')}
          </Button>
        )}
      </Group>
      {selected && selected.size === 0 && (
        <Text size="sm">{t('staff.schedule.selectDaysHint')}</Text>
      )}
      {selected && selected.size > 0 && (
        <SelectionActions
          {...props}
          count={selected.size}
          apply={(fill) =>
            props.save(
              changeCells(
                [...selected].map((date) => ({ person: person.id, date })),
                fill,
                opening,
              ),
              stopSelecting,
            )
          }
          unselect={() => setSelected(new Set())}
        />
      )}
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
              aria-pressed={selected && selected.has(day.date)}
              onClick={() => (selected ? toggle(day.date) : setEditing(day.date))}
              py="xs"
              style={{ borderBottom: '1px solid var(--mantine-color-default-border)' }}
            >
              <Group justify="space-between">
                <Group gap="sm" wrap="nowrap">
                  {selected && (
                    <Checkbox.Indicator checked={selected.has(day.date)} disabled={!open} />
                  )}
                  <Text size="sm" c={open ? undefined : 'dimmed'}>
                    {formatShortDay(day.date)}
                  </Text>
                </Group>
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
        <TimePicker label={t('staff.schedule.start')} value={start} onChange={setStart} />
        <TimePicker label={t('staff.schedule.end')} value={end} onChange={setEnd} />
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
