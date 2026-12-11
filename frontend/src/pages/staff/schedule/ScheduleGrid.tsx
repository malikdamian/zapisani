import {
  Button,
  ColorSwatch,
  Group,
  Paper,
  Table,
  Text,
  UnstyledButton,
  VisuallyHidden,
} from '@mantine/core'
import { TimeInput } from '@mantine/dates'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type {
  ShiftCellRequest,
  StaffMember,
  TimeOffKindEnum,
  WorkShift,
} from '../../../api/generated/model'
import { formatDayOfMonth, formatDuration, formatWeekdayShort } from '../../../lib/format'
import classes from './ScheduleGrid.module.css'
import {
  type Cell,
  cellKey,
  changeCells,
  type Day,
  type Fill,
  fullName,
  shiftLabel,
  type Times,
} from './schedule'

export type ScheduleViewProps = {
  days: Day[]
  people: StaffMember[]
  opening: ReadonlyMap<string, Times | null>
  cells: ReadonlyMap<string, WorkShift[]>
  /** The kind of approved time off on a person's day; null when the user may not see it. */
  daysOff: ReadonlyMap<string, TimeOffKindEnum | null>
  totals: ReadonlyMap<number, number>
  presets: Times[]
  canEdit: (person: StaffMember) => boolean
  save: (cells: ShiftCellRequest[], onDone: () => void) => void
  saving: boolean
}

/** The month as people × days. Selected days get hours or are cleared together. */
/** ``perDay`` (people at work each day) only when the user sees the whole team. */
export function ScheduleGrid(props: ScheduleViewProps & { perDay?: ReadonlyMap<string, number> }) {
  const { days, people, opening, cells, daysOff, totals, perDay, canEdit } = props
  const { t } = useTranslation()
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set())

  const toggle = (keys: string[], value: boolean) =>
    setSelected((current) => {
      const next = new Set(current)
      for (const key of keys) {
        if (value) next.add(key)
        else next.delete(key)
      }
      return next
    })
  const openDays = (person: StaffMember) =>
    days.filter((day) => opening.get(day.date)).map((day) => cellKey(person.id, day.date))
  const selection: Cell[] = [...selected].map((key) => {
    const [person, date] = key.split(':')
    return { person: Number(person), date }
  })

  return (
    <>
      {selected.size > 0 && (
        <SelectionActions
          {...props}
          count={selected.size}
          apply={(fill) =>
            props.save(changeCells(selection, fill, opening), () => setSelected(new Set()))
          }
          unselect={() => setSelected(new Set())}
        />
      )}
      <Table.ScrollContainer minWidth={200 + days.length * 46}>
        <Table withTableBorder withColumnBorders verticalSpacing={0} horizontalSpacing="xs">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('staff.schedule.person')}</Table.Th>
              {days.map((day) => (
                <Table.Th key={day.date} ta="center" px={0}>
                  <Text size="xs" c="dimmed">
                    {formatWeekdayShort(day.weekday)}
                  </Text>
                  <Text size="sm" fw={600} c={opening.get(day.date) ? undefined : 'dimmed'}>
                    {day.day}
                  </Text>
                </Table.Th>
              ))}
              <Table.Th ta="right">{t('staff.schedule.hours')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {people.map((person) => {
              const editable = canEdit(person)
              const rowKeys = openDays(person)
              const rowSelected = rowKeys.length > 0 && rowKeys.every((key) => selected.has(key))
              const name = fullName(person)
              return (
                <Table.Tr key={person.id} style={person.is_active ? undefined : { opacity: 0.6 }}>
                  <Table.Td>
                    <UnstyledButton
                      disabled={!editable}
                      onClick={() => toggle(rowKeys, !rowSelected)}
                      aria-label={t('staff.schedule.selectRow', { name })}
                    >
                      <Group gap={6} wrap="nowrap">
                        <ColorSwatch color={person.color ?? 'transparent'} size={12} />
                        <Text size="sm" lineClamp={1}>
                          {name}
                        </Text>
                      </Group>
                    </UnstyledButton>
                  </Table.Td>
                  {days.map((day) => {
                    const key = cellKey(person.id, day.date)
                    const shifts = cells.get(key) ?? []
                    const open = opening.get(day.date)
                    const off = daysOff.has(key)
                    const kind = daysOff.get(key) ?? null
                    const worked = shifts.length > 0 && !off
                    const labels = (
                      <>
                        {off && (
                          <Text size="xs" fw={600} lh={1.2}>
                            {kind
                              ? t(`staff.timeOff.short.${kind}`)
                              : t('staff.timeOff.short.hidden')}
                          </Text>
                        )}
                        {shifts.map((shift) => (
                          <Text
                            key={shift.id}
                            size="xs"
                            lh={1.2}
                            td={off ? 'line-through' : undefined}
                            c={off ? 'dimmed' : undefined}
                          >
                            {shiftLabel(shift.start_time, shift.end_time)}
                          </Text>
                        ))}
                      </>
                    )
                    return (
                      <Table.Td
                        key={day.date}
                        className={`${classes.cell} ${worked ? classes.planned : ''}`}
                        data-closed={open ? undefined : true}
                        data-off={off || undefined}
                        data-kind-hidden={(off && !kind) || undefined}
                        data-selected={selected.has(key) || undefined}
                        style={worked ? { backgroundColor: person.color } : undefined}
                      >
                        {editable && open ? (
                          <UnstyledButton
                            className={classes.cellButton}
                            aria-pressed={selected.has(key)}
                            aria-label={t('staff.schedule.cell', {
                              name,
                              date: formatDayOfMonth(day.date),
                            })}
                            onClick={() => toggle([key], !selected.has(key))}
                          >
                            {labels}
                          </UnstyledButton>
                        ) : (
                          labels
                        )}
                      </Table.Td>
                    )
                  })}
                  <Table.Td ta="right">
                    <Text size="sm" style={{ whiteSpace: 'nowrap' }}>
                      {formatDuration(totals.get(person.id) ?? 0)}
                    </Text>
                  </Table.Td>
                </Table.Tr>
              )
            })}
          </Table.Tbody>
          {perDay && (
            <Table.Tfoot>
              <Table.Tr>
                <Table.Th>
                  <Text size="xs" c="dimmed">
                    {t('staff.schedule.peopleAtWork')}
                  </Text>
                </Table.Th>
                {days.map((day) => (
                  <Table.Td key={day.date} ta="center" px={0}>
                    <Text size="xs" c="dimmed">
                      {perDay.get(day.date) ?? ''}
                    </Text>
                  </Table.Td>
                ))}
                <Table.Td>
                  <VisuallyHidden>{t('staff.schedule.hours')}</VisuallyHidden>
                </Table.Td>
              </Table.Tr>
            </Table.Tfoot>
          )}
        </Table>
      </Table.ScrollContainer>
    </>
  )
}

type ActionsProps = Pick<ScheduleViewProps, 'presets' | 'saving'> & {
  count: number
  apply: (fill: Fill) => void
  unselect: () => void
}

function SelectionActions({ presets, saving, count, apply, unselect }: ActionsProps) {
  const { t } = useTranslation()
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const validTimes = Boolean(start && end && start < end)

  return (
    <Paper withBorder shadow="sm" p="xs" className={classes.actions}>
      <Group gap="xs">
        <Text size="sm" fw={500}>
          {t('staff.schedule.selected', { count })}
        </Text>
        <Button
          size="xs"
          variant="light"
          disabled={saving}
          onClick={() => apply({ kind: 'openingHours' })}
        >
          {t('staff.schedule.openingHours')}
        </Button>
        {presets.map((preset) => (
          <Button
            key={`${preset.start}-${preset.end}`}
            size="xs"
            variant="light"
            disabled={saving}
            onClick={() => apply({ kind: 'times', ...preset })}
          >
            {shiftLabel(preset.start, preset.end)}
          </Button>
        ))}
        <Group gap={4} wrap="nowrap">
          <TimeInput
            size="xs"
            value={start}
            onChange={(event) => setStart(event.currentTarget.value)}
            aria-label={t('staff.schedule.start')}
          />
          <Text size="sm">{t('salon.hours.separator')}</Text>
          <TimeInput
            size="xs"
            value={end}
            onChange={(event) => setEnd(event.currentTarget.value)}
            aria-label={t('staff.schedule.end')}
          />
          <Button
            size="xs"
            disabled={!validTimes}
            loading={saving}
            onClick={() => apply({ kind: 'times', start, end })}
          >
            {t('staff.schedule.set')}
          </Button>
        </Group>
        <Button
          size="xs"
          variant="light"
          color="red"
          disabled={saving}
          onClick={() => apply({ kind: 'clear' })}
        >
          {t('staff.schedule.clear')}
        </Button>
        <Button size="xs" variant="subtle" onClick={unselect}>
          {t('staff.schedule.unselect')}
        </Button>
      </Group>
    </Paper>
  )
}
