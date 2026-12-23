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
import { TimePicker } from '@mantine/dates'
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
  hourLabel,
  shiftLabel,
  type Times,
} from './schedule'
import { useGridSelection } from './useGridSelection'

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

// A whole month fits a 1440 px screen next to the menu.
const NAME_WIDTH = 140
const HOURS_WIDTH = 64
const DAY_WIDTH = 30

/** The month as people × days. Selected days get hours or are cleared together.
 * ``perDay`` (people at work each day) only when the user sees the whole team. */
export function ScheduleGrid(
  props: ScheduleViewProps & {
    perDay?: ReadonlyMap<string, number>
    /** A click on a person's name. */
    onPerson: (person: number) => void
  },
) {
  const { days, people, opening, cells, daysOff, totals, perDay, canEdit } = props
  const { t } = useTranslation()
  const editable = new Set(people.filter(canEdit).map((person) => person.id))
  const canSelect = ({ person, date }: Cell) => editable.has(person) && Boolean(opening.get(date))
  const { table, selected, shown, isDragging, toggle, clear, onPointerDown, onClick } =
    useGridSelection({
      people: people.map((person) => person.id),
      dates: days.map((day) => day.date),
      canSelect,
      stickyWidth: NAME_WIDTH,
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
          apply={(fill) => props.save(changeCells(selection, fill, opening), clear)}
          unselect={clear}
        />
      )}
      <Table.ScrollContainer minWidth={NAME_WIDTH + HOURS_WIDTH + days.length * DAY_WIDTH}>
        <Table
          ref={table}
          className={classes.grid}
          data-dragging={isDragging || undefined}
          withTableBorder
          withColumnBorders
          verticalSpacing={0}
          horizontalSpacing="xs"
        >
          <Table.Thead>
            <Table.Tr>
              <Table.Th className={classes.name}>{t('staff.schedule.person')}</Table.Th>
              {days.map((day) => {
                const keys = people
                  .filter((person) => canSelect({ person: person.id, date: day.date }))
                  .map((person) => cellKey(person.id, day.date))
                const all = keys.length > 0 && keys.every((key) => selected.has(key))
                const label = (
                  <>
                    <Text size="xs" c="dimmed">
                      {formatWeekdayShort(day.weekday)}
                    </Text>
                    <Text size="sm" fw={600} c={opening.get(day.date) ? undefined : 'dimmed'}>
                      {day.day}
                    </Text>
                  </>
                )
                return (
                  <Table.Th key={day.date} ta="center" px={0}>
                    {keys.length > 0 ? (
                      <UnstyledButton
                        w="100%"
                        ta="center"
                        aria-pressed={all}
                        aria-label={t('staff.schedule.selectDay', {
                          date: formatDayOfMonth(day.date),
                        })}
                        onClick={() => toggle(keys, !all)}
                      >
                        {label}
                      </UnstyledButton>
                    ) : (
                      label
                    )}
                  </Table.Th>
                )
              })}
              <Table.Th ta="right">{t('staff.schedule.hours')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {people.map((person) => {
              const rowKeys = openDays(person)
              const rowSelected = rowKeys.length > 0 && rowKeys.every((key) => selected.has(key))
              const name = fullName(person)
              return (
                <Table.Tr key={person.id} style={person.is_active ? undefined : { opacity: 0.6 }}>
                  <Table.Td className={classes.name}>
                    <UnstyledButton
                      disabled={!editable.has(person.id)}
                      onClick={() => {
                        toggle(rowKeys, !rowSelected)
                        props.onPerson(person.id)
                      }}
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
                    const cell = { person: person.id, date: day.date }
                    const key = cellKey(person.id, day.date)
                    const shifts = cells.get(key) ?? []
                    const open = opening.get(day.date)
                    const off = daysOff.has(key)
                    const kind = daysOff.get(key) ?? null
                    const worked = shifts.length > 0 && !off
                    const labels = (
                      <>
                        {off && (
                          <Text fz={10} fw={600} lh={1.2}>
                            {kind
                              ? t(`staff.timeOff.short.${kind}`)
                              : t('staff.timeOff.short.hidden')}
                          </Text>
                        )}
                        {shifts.map((shift) => (
                          <Text
                            key={shift.id}
                            fz={11}
                            lh={1.2}
                            td={off ? 'line-through' : undefined}
                            c={off ? 'dimmed' : undefined}
                          >
                            {hourLabel(shift.start_time)}
                            <br />
                            {hourLabel(shift.end_time)}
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
                        data-selected={shown.has(key) || undefined}
                        data-person={person.id}
                        data-date={day.date}
                        style={worked ? { backgroundColor: person.color } : undefined}
                      >
                        {canSelect(cell) ? (
                          <UnstyledButton
                            className={classes.cellButton}
                            aria-pressed={shown.has(key)}
                            aria-label={t('staff.schedule.cell', {
                              name,
                              date: formatDayOfMonth(day.date),
                            })}
                            onPointerDown={(event) => onPointerDown(event, cell)}
                            onClick={(event) => onClick(cell, event.shiftKey)}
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
                <Table.Th className={classes.name}>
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

/** What to do with the selected days: the opening hours, usual or typed times, or nothing. */
export function SelectionActions({ presets, saving, count, apply, unselect }: ActionsProps) {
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
        <Group gap={4}>
          <TimePicker
            size="xs"
            value={start}
            onChange={setStart}
            aria-label={t('staff.schedule.start')}
          />
          <Text size="sm">{t('salon.hours.separator')}</Text>
          <TimePicker
            size="xs"
            value={end}
            onChange={setEnd}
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
