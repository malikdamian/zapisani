import {
  Alert,
  Button,
  Checkbox,
  Chip,
  ColorSwatch,
  Group,
  Modal,
  Radio,
  SegmentedControl,
  Select,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type {
  BlockOccurrence,
  PatchedCalendarBlockRequest,
  SchedulingBlocksPartialUpdateScope,
  StaffMember,
} from '../../api/generated/model'
import {
  schedulingBlocksCreate,
  schedulingBlocksDestroy,
  schedulingBlocksPartialUpdate,
  useSchedulingBlockKindsList,
} from '../../api/generated/scheduling/scheduling'
import { useCurrentUser } from '../../auth/useMe'
import { APP_TIME_ZONE, formatDayInText } from '../../lib/format'
import {
  blockPeople,
  fromRule,
  isLastOf,
  NO_REPEAT,
  nthOf,
  type Repeat,
  repeatFor,
  repeatText,
  salonDay,
  toRule,
  WEEKDAYS,
  weekdayOf,
} from './blocks'
import { staffName } from './calendar'
import { startsAt, timeOptions } from './visitForm'

const TIMES = timeOptions()
const DEFAULT_MINUTES = 60

/** A new block (a day, a time and a person from the grid) or an occurrence to change. */
export type BlockDraft = {
  occurrence?: BlockOccurrence
  day?: string
  time?: string
  person?: number
}

type Scope = SchedulingBlocksPartialUpdateScope

const hm = (value: string) => dayjs(value).tz(APP_TIME_ZONE).format('HH:mm')

/** "09:00" plus minutes, at most 23:55 (a block ends the day it starts). */
function addMinutes(time: string, minutes: number): string {
  const [hours, rest] = time.split(':').map(Number)
  const total = Math.min(hours * 60 + rest + minutes, 23 * 60 + 55)
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`
}

/** Nowa blokada / Zmień blokadę (BLK-2, mockup "Blokada"). */
export function BlockModal({
  draft,
  people,
  onClose,
}: {
  draft: BlockDraft | null
  people: readonly StaffMember[]
  onClose: () => void
}) {
  const { t } = useTranslation()
  return (
    <Modal
      opened={draft !== null}
      onClose={onClose}
      size="lg"
      title={t(draft?.occurrence ? 'blocks.editTitle' : 'blocks.newTitle')}
    >
      {draft && (
        <BlockForm
          key={
            draft.occurrence
              ? `${draft.occurrence.block}-${draft.occurrence.original_start}`
              : 'new'
          }
          draft={draft}
          people={people}
          onClose={onClose}
        />
      )}
    </Modal>
  )
}

function BlockForm({
  draft,
  people,
  onClose,
}: {
  draft: BlockDraft
  people: readonly StaffMember[]
  onClose: () => void
}) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const queryClient = useQueryClient()
  const kinds = useSchedulingBlockKindsList()
  const who = blockPeople(me)
  const occurrence = draft.occurrence
  const [kind, setKind] = useState<number | null>(occurrence?.kind ?? null)
  const [title, setTitle] = useState(occurrence?.title ?? '')
  const [titleTouched, setTitleTouched] = useState(Boolean(occurrence))
  const [note, setNote] = useState(occurrence?.note ?? '')
  const [wholeTeam, setWholeTeam] = useState(occurrence?.whole_team ?? false)
  const [chosen, setChosen] = useState<number[]>(
    occurrence?.staff_members ??
      (who === 'own' && me.staff_member !== null
        ? [me.staff_member]
        : draft.person !== undefined
          ? [draft.person]
          : []),
  )
  const [day, setDay] = useState(
    occurrence ? salonDay(occurrence.starts_at) : (draft.day ?? dayjs().format('YYYY-MM-DD')),
  )
  const [from, setFrom] = useState(occurrence ? hm(occurrence.starts_at) : (draft.time ?? '09:00'))
  const [to, setTo] = useState(
    occurrence ? hm(occurrence.ends_at) : addMinutes(draft.time ?? '09:00', DEFAULT_MINUTES),
  )
  const [allDay, setAllDay] = useState(occurrence?.all_day ?? false)
  const [repeat, setRepeat] = useState<Repeat>(occurrence ? fromRule(occurrence.rrule) : NO_REPEAT)
  const [asking, setAsking] = useState<'save' | 'delete' | null>(null)
  const [scope, setScope] = useState<Scope>('this')
  const [saving, setSaving] = useState(false)

  const active = (kinds.data ?? []).filter((item) => !item.is_archived || item.id === kind)
  const chosenKind = active.find((item) => item.id === kind) ?? active[0]
  const kindId = kind ?? chosenKind?.id ?? null
  const shownTitle = titleTouched ? title : (chosenKind?.name ?? '')
  const rule = toRule(repeat, day)
  const repeats = Boolean(occurrence?.rrule)
  const team = who === 'all' && wholeTeam
  const peopleNames = people
    .filter((person) => chosen.includes(person.id))
    .map(staffName)
    .join(', ')
  const summary = [
    shownTitle,
    allDay ? t('blocks.allDay') : `${from.replace(/^0/, '')}–${to.replace(/^0/, '')}`,
    team ? t('blocks.wholeTeamShort') : peopleNames || t('blocks.nobody'),
    repeat.freq === 'none' ? formatDayInText(day) : repeatText(t, rule),
  ].join(' · ')
  const ready = kindId !== null && (team || chosen.length > 0) && (allDay || from < to)

  const pickKind = (id: number) => {
    setKind(id)
    const picked = active.find((item) => item.id === id)
    if (!occurrence && picked?.default_minutes) setTo(addMinutes(from, picked.default_minutes))
  }

  const body = (): PatchedCalendarBlockRequest => ({
    kind: kindId ?? undefined,
    title: shownTitle,
    note,
    starts_at: startsAt(day, allDay ? '00:00' : from),
    ends_at: startsAt(day, allDay ? '23:55' : to),
    all_day: allDay,
    whole_team: team,
    staff_members: team ? [] : chosen,
    rrule: rule,
  })

  /** Only what changed: "Tylko ten" with only new times stays an exception of the series. */
  const changes = (chosenScope: Scope): PatchedCalendarBlockRequest => {
    const all = body()
    if (!occurrence) return all
    const result: PatchedCalendarBlockRequest = {}
    if (all.kind !== occurrence.kind) result.kind = all.kind
    if (all.title !== occurrence.title) result.title = all.title
    if (all.note !== occurrence.note) result.note = all.note
    if (all.whole_team !== occurrence.whole_team) result.whole_team = all.whole_team
    const same =
      [...(all.staff_members ?? [])].sort().join() === [...occurrence.staff_members].sort().join()
    if (!same) result.staff_members = all.staff_members
    if (all.all_day !== occurrence.all_day) result.all_day = all.all_day
    if (
      dayjs(all.starts_at).valueOf() !== dayjs(occurrence.starts_at).valueOf() ||
      (!all.all_day && dayjs(all.ends_at).valueOf() !== dayjs(occurrence.ends_at).valueOf())
    ) {
      result.starts_at = all.starts_at
      result.ends_at = all.ends_at
    }
    if (all.rrule !== occurrence.rrule && (!repeats || chosenScope !== 'this')) {
      result.rrule = all.rrule
    }
    return result
  }

  const done = async (message: string) => {
    await queryClient.invalidateQueries({
      predicate: ({ queryKey }) => String(queryKey[0]).startsWith('/api/scheduling/'),
    })
    notifications.show({ color: 'green', message })
    onClose()
  }

  const run = async (action: () => Promise<unknown>, message: string) => {
    setSaving(true)
    try {
      await action()
      await done(message)
    } finally {
      setSaving(false)
    }
  }

  const scoped = (chosenScope: Scope) =>
    repeats && occurrence
      ? { scope: chosenScope, occurrence_start: occurrence.original_start }
      : undefined

  const save = (chosenScope: Scope) =>
    run(
      () =>
        occurrence
          ? schedulingBlocksPartialUpdate(
              occurrence.block,
              changes(chosenScope),
              scoped(chosenScope),
            )
          : schedulingBlocksCreate(body() as Required<PatchedCalendarBlockRequest>),
      t('blocks.saved'),
    )

  const remove = (chosenScope: Scope) =>
    run(
      () =>
        occurrence
          ? schedulingBlocksDestroy(occurrence.block, scoped(chosenScope))
          : Promise.resolve(),
      t('blocks.deleted'),
    )

  if (asking && occurrence) {
    return (
      <Stack>
        <Text fw={600}>
          {t(asking === 'save' ? 'blocks.scope.saveTitle' : 'blocks.scope.deleteTitle')}
        </Text>
        <Text size="sm" c="dimmed">
          {occurrence.title} · {repeatText(t, occurrence.rrule)}
        </Text>
        <Radio.Group value={scope} onChange={(value) => setScope(value as Scope)}>
          <Stack gap="xs">
            {(['this', 'following', 'all'] as const).map((value) => (
              <Radio
                key={value}
                value={value}
                label={t(`blocks.scope.${value}`)}
                description={t(`blocks.scope.${value}Hint`, {
                  date: formatDayInText(salonDay(occurrence.original_start)),
                })}
              />
            ))}
          </Stack>
        </Radio.Group>
        <Group justify="flex-end">
          <Button variant="default" onClick={() => setAsking(null)}>
            {t('common.cancel')}
          </Button>
          <Button
            color={asking === 'delete' ? 'red' : undefined}
            loading={saving}
            onClick={() => void (asking === 'save' ? save(scope) : remove(scope))}
          >
            {t(asking === 'save' ? 'common.save' : 'blocks.delete')}
          </Button>
        </Group>
      </Stack>
    )
  }

  return (
    <Stack>
      <Stack gap={6}>
        <Text fw={500} size="sm">
          {t('blocks.kind')}
        </Text>
        <Group gap={6}>
          {active.map((item) => (
            <Chip key={item.id} checked={item.id === kindId} onChange={() => pickKind(item.id)}>
              <Group gap={6} wrap="nowrap">
                <ColorSwatch color={item.color ?? '#868E96'} size={10} />
                {item.name}
              </Group>
            </Chip>
          ))}
        </Group>
      </Stack>
      <TextInput
        label={t('blocks.title')}
        value={shownTitle}
        onChange={(event) => {
          setTitle(event.currentTarget.value)
          setTitleTouched(true)
        }}
      />
      <Stack gap={6}>
        <Text fw={500} size="sm">
          {t('blocks.forWhom')}
        </Text>
        {who === 'all' && (
          <Checkbox
            label={t('blocks.wholeTeam')}
            checked={wholeTeam}
            onChange={(event) => setWholeTeam(event.currentTarget.checked)}
          />
        )}
        {!team && (
          <Chip.Group
            multiple
            value={chosen.map(String)}
            onChange={(values) => setChosen(values.map(Number))}
          >
            <Group gap={6}>
              {people
                .filter((person) => who === 'all' || person.id === me.staff_member)
                .map((person) => (
                  <Chip key={person.id} value={String(person.id)}>
                    <Group gap={6} wrap="nowrap">
                      <ColorSwatch color={person.color ?? '#E9ECEF'} size={10} />
                      {staffName(person)}
                    </Group>
                  </Chip>
                ))}
            </Group>
          </Chip.Group>
        )}
      </Stack>
      <Group gap="sm" align="flex-end">
        <DatePickerInput
          label={t('blocks.day')}
          value={day}
          onChange={(value) => value && setDay(dayjs(value).format('YYYY-MM-DD'))}
          valueFormat="dd DD.MM.YYYY"
          w={170}
        />
        {!allDay && (
          <>
            <Select
              label={t('blocks.from')}
              data={TIMES}
              value={from}
              onChange={(value) => value && setFrom(value)}
              searchable
              w={100}
              maxDropdownHeight={240}
            />
            <Select
              label={t('blocks.to')}
              data={TIMES}
              value={to}
              onChange={(value) => value && setTo(value)}
              searchable
              w={100}
              maxDropdownHeight={240}
              error={from >= to ? t('blocks.endBeforeStart') : undefined}
            />
          </>
        )}
        <Checkbox
          mb={8}
          label={t('blocks.allDay')}
          checked={allDay}
          onChange={(event) => setAllDay(event.currentTarget.checked)}
        />
      </Group>
      <RepeatFields day={day} repeat={repeat} onChange={setRepeat} />
      <TextInput
        label={t('blocks.note')}
        value={note}
        onChange={(event) => setNote(event.currentTarget.value)}
      />
      <Alert variant="light" color="brand" py={8}>
        <Text size="sm">{summary}</Text>
      </Alert>
      <Text size="xs" c="dimmed">
        {t('blocks.explain')}
      </Text>
      <Group justify="space-between">
        <div>
          {occurrence && (
            <Button
              variant="subtle"
              color="red"
              onClick={() => (repeats ? setAsking('delete') : void remove('all'))}
            >
              {t('blocks.delete')}
            </Button>
          )}
        </div>
        <Group>
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button
            disabled={!ready}
            loading={saving}
            onClick={() => (repeats ? setAsking('save') : void save('all'))}
          >
            {t('blocks.save')}
          </Button>
        </Group>
      </Group>
    </Stack>
  )
}

function RepeatFields({
  day,
  repeat,
  onChange,
}: {
  day: string
  repeat: Repeat
  onChange: (repeat: Repeat) => void
}) {
  const { t } = useTranslation()
  const weekday = weekdayOf(day)
  return (
    <Stack gap={8}>
      <Text fw={500} size="sm">
        {t('blocks.repeat.label')}
      </Text>
      <SegmentedControl
        w="fit-content"
        value={repeat.freq}
        onChange={(value) => onChange(repeatFor(value as Repeat['freq'], day, repeat))}
        data={(['none', 'daily', 'weekly', 'monthly'] as const).map((value) => ({
          value,
          label: t(`blocks.repeat.${value}`),
        }))}
      />
      {repeat.freq === 'daily' && (
        <Text size="xs" c="dimmed">
          {t('blocks.repeat.dailyHint')}
        </Text>
      )}
      {repeat.freq === 'weekly' && (
        <Chip.Group
          multiple
          value={repeat.weekdays}
          onChange={(values) =>
            values.length > 0 && onChange({ ...repeat, weekdays: values as Repeat['weekdays'] })
          }
        >
          <Group gap={4}>
            {WEEKDAYS.map((value) => (
              <Chip key={value} value={value} size="xs">
                {t(`blocks.weekdays.${value}`)}
              </Chip>
            ))}
          </Group>
        </Chip.Group>
      )}
      {repeat.freq === 'monthly' && (
        <Radio.Group
          value={repeat.monthly}
          onChange={(value) => onChange({ ...repeat, monthly: value as Repeat['monthly'] })}
        >
          <Stack gap={6}>
            <Radio value="day" label={t('blocks.repeat.monthDay', { day: dayjs(day).date() })} />
            {nthOf(day) <= 4 && (
              <Radio
                value="nth"
                label={t('blocks.repeat.nth', {
                  nth: nthOf(day),
                  weekday: t(`blocks.weekdaysOn.${weekday}`),
                })}
              />
            )}
            {isLastOf(day) && (
              <Radio
                value="last"
                label={t('blocks.repeat.last', { weekday: t(`blocks.lastWeekday.${weekday}`) })}
              />
            )}
          </Stack>
        </Radio.Group>
      )}
      {repeat.freq !== 'none' && (
        <Group gap="sm" align="center">
          <Text size="sm">{t('blocks.repeat.end')}</Text>
          <SegmentedControl
            size="xs"
            value={repeat.until ? 'until' : 'never'}
            onChange={(value) =>
              onChange({
                ...repeat,
                until: value === 'until' ? dayjs(day).add(3, 'month').format('YYYY-MM-DD') : null,
              })
            }
            data={[
              { value: 'never', label: t('blocks.repeat.never') },
              { value: 'until', label: t('blocks.repeat.untilDay') },
            ]}
          />
          {repeat.until && (
            <DatePickerInput
              size="xs"
              aria-label={t('blocks.repeat.untilDay')}
              value={repeat.until}
              minDate={day}
              onChange={(value) =>
                value && onChange({ ...repeat, until: dayjs(value).format('YYYY-MM-DD') })
              }
              valueFormat="DD.MM.YYYY"
              w={130}
            />
          )}
        </Group>
      )}
    </Stack>
  )
}
