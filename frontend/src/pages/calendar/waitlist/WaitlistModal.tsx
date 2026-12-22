import {
  Alert,
  Button,
  Chip,
  Group,
  Input,
  Modal,
  NumberInput,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
} from '@mantine/core'
import { DatePickerInput, TimePicker } from '@mantine/dates'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import type { WaitlistEntry } from '../../../api/generated/model'
import { useSchedulingOpeningHoursList } from '../../../api/generated/scheduling/scheduling'
import {
  useServicesCategoriesList,
  useServicesList,
} from '../../../api/generated/services/services'
import { useStaffMembersList } from '../../../api/generated/staff/staff'
import {
  useWaitlistCreate,
  useWaitlistPartialUpdate,
} from '../../../api/generated/waitlist/waitlist'
import { formatWeekdayShort } from '../../../lib/format'
import { clientName } from '../../clients/clients'
import { todayInApp } from '../../vouchers/vouchers'
import { pickerName } from '../calendar'
import { ClientSection } from '../ClientSection'
import { type NewClient, useSaveClient, type VisitClient } from '../newClient'
import { serviceFilter } from '../serviceFilter'
import { serviceGroups } from '../visitForm'
import { useWaitlistTexts } from './useWaitlistTexts'
import {
  addDays,
  DAY_PARTS,
  type DayPart,
  entryRequest,
  formHours,
  formProblems,
  rangeText,
  startForm,
  useRefreshWaitlist,
  WAIT_DAYS,
  type WaitlistDraft,
  type WaitlistForm,
} from './waitlist'

// The value of the "anyone" and "any day" chips; the others are ids and weekday numbers.
const ANY = 'any'
const NOTE_LENGTH = 500

type Props = { draft: WaitlistDraft | null; onClose: () => void; onSaved?: () => void }

/** "Dopisz do listy oczekujących" (WL-2, mockup "Dopisz"), also for changing an entry. */
export function WaitlistModal({ draft, onClose, onSaved }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  return (
    <Modal
      opened={draft !== null}
      onClose={onClose}
      title={t(draft?.entry ? 'waitlist.form.editTitle' : 'waitlist.form.title')}
      size="lg"
      fullScreen={isPhone}
    >
      {draft && (
        <EntryForm
          draft={draft}
          onCancel={onClose}
          onSaved={() => {
            onClose()
            onSaved?.()
          }}
        />
      )}
    </Modal>
  )
}

type FormProps = { draft: WaitlistDraft; onCancel: () => void; onSaved: () => void }

function EntryForm({ draft, onCancel, onSaved }: FormProps) {
  const { t } = useTranslation()
  const texts = useWaitlistTexts()
  const refresh = useRefreshWaitlist()
  const services = useServicesList()
  const categories = useServicesCategoriesList()
  const staff = useStaffMembersList()
  const hours = useSchedulingOpeningHoursList()
  const saveClient = useSaveClient()
  const mutation = { meta: { errorHandledInline: true } }
  const create = useWaitlistCreate({ mutation })
  const change = useWaitlistPartialUpdate({ mutation })
  const today = todayInApp()
  const [form, setForm] = useState<WaitlistForm>(() => startForm(draft, today))
  const [client, setClient] = useState<VisitClient | null>(
    draft.entry?.client_info ?? draft.client ?? null,
  )
  const [newClient, setNewClient] = useState<NewClient | null>(draft.newClient ?? null)
  const [tried, setTried] = useState(false)
  const [error, setError] = useState<string>()

  const edit = (changes: Partial<WaitlistForm>) => setForm((now) => ({ ...now, ...changes }))
  const service = services.data?.find((item) => item.id === form.service)
  const active = (staff.data ?? []).filter(
    (item) => item.is_active !== false && item.takes_bookings !== false,
  )
  const doing = form.service
    ? active.filter((item) => (item.services ?? []).includes(form.service as number))
    : active
  // A chosen person stays visible, also when she no longer does the service.
  const people = active.filter((item) => doing.includes(item) || form.people.includes(item.id))
  const groups = serviceGroups(categories.data ?? [], services.data ?? [], '').map((group) => ({
    group: group.category.name,
    items: group.services.map((item) => ({ value: String(item.id), label: item.name })),
  }))
  // Days the salon is closed every week are not offered, unless the entry has one.
  const weekdays = [0, 1, 2, 3, 4, 5, 6].filter(
    (day) =>
      form.weekdays.includes(day) ||
      !hours.data?.some((row) => row.weekday === day && row.is_closed),
  )
  const problems = formProblems(form)
  const hasClient =
    client !== null || Boolean(newClient && newClient.first_name.trim() && newClient.phone.trim())
  const ready = hasClient && problems.length === 0
  const [timeFrom, timeTo] = formHours(form)

  /** A click on "any" clears the choice; a click on another chip replaces "any". */
  const choose = (values: string[], chosen: number[]) =>
    values.includes(ANY) && chosen.length > 0
      ? []
      : values.filter((value) => value !== ANY).map(Number)

  const save = async () => {
    setTried(true)
    if (!ready) return
    setError(undefined)
    try {
      let chosen = client
      if (!chosen && newClient) {
        chosen = await saveClient.save(newClient)
        // A failed save then keeps the client instead of adding her twice.
        setClient(chosen)
        setNewClient(null)
      }
      if (!chosen) return
      const data = entryRequest(form, chosen.id)
      const saved: WaitlistEntry = draft.entry
        ? await change.mutateAsync({ id: draft.entry.id, data })
        : await create.mutateAsync({ data })
      notifications.show({
        color: 'green',
        message: t(draft.entry ? 'waitlist.changed' : 'waitlist.added', {
          client: clientName(saved.client_info),
        }),
      })
      void refresh()
      onSaved()
    } catch (problem) {
      const messages = apiErrorMessages(problem)
      setError(messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'))
      void refresh()
    }
  }

  return (
    <Stack gap="md">
      <ClientSection
        client={client}
        onClient={setClient}
        newClient={newClient}
        onNewClient={setNewClient}
      />
      {tried && !hasClient && (
        <Text size="sm" c="red">
          {t('waitlist.form.clientMissing')}
        </Text>
      )}
      <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="sm">
        <Select
          label={t('visit.service')}
          placeholder={t('visit.serviceSearch')}
          data={groups}
          value={form.service === null ? null : String(form.service)}
          onChange={(value) => {
            const id = value ? Number(value) : null
            const does = (person: number) =>
              active.some((item) => item.id === person && (item.services ?? []).includes(id ?? 0))
            edit({ service: id, minutes: null, people: form.people.filter(does) })
          }}
          filter={serviceFilter}
          searchable
          nothingFoundMessage={t('visit.noServices')}
          error={tried && problems.includes('service') && t('waitlist.form.serviceMissing')}
        />
        <NumberInput
          label={t('visit.duration')}
          placeholder={service?.duration_minutes ? String(service.duration_minutes) : undefined}
          value={form.minutes ?? ''}
          onChange={(value) => edit({ minutes: typeof value === 'number' ? value : null })}
          min={5}
          max={600}
          step={5}
        />
      </SimpleGrid>

      <Chips label={t('waitlist.form.people')}>
        <Chip.Group
          multiple
          value={form.people.length ? form.people.map(String) : [ANY]}
          onChange={(values) => edit({ people: choose(values, form.people) })}
        >
          <Chip value={ANY}>{t('waitlist.form.anyone')}</Chip>
          {people.map((item) => (
            <Chip key={item.id} value={String(item.id)}>
              {pickerName(item, active)}
            </Chip>
          ))}
        </Chip.Group>
      </Chips>

      <Chips label={t('waitlist.form.days')}>
        <Chip.Group
          multiple
          value={form.weekdays.length ? form.weekdays.map(String) : [ANY]}
          onChange={(values) =>
            edit({ weekdays: choose(values, form.weekdays).sort((a, b) => a - b) })
          }
        >
          <Chip value={ANY}>{t('waitlist.form.any')}</Chip>
          {weekdays.map((day) => (
            <Chip key={day} value={String(day)}>
              {formatWeekdayShort(day)}
            </Chip>
          ))}
        </Chip.Group>
      </Chips>

      <Chips
        label={t('waitlist.form.hours')}
        error={problems.includes('hours') ? t('waitlist.form.hoursWrong') : undefined}
      >
        <Chip.Group value={form.part} onChange={(value) => edit({ part: value as DayPart })}>
          {DAY_PARTS.map((part) => (
            <Chip key={part} value={part}>
              {t(`waitlist.form.parts.${part}`)}
            </Chip>
          ))}
        </Chip.Group>
        {form.part === 'own' && (
          <Group gap="xs" wrap="nowrap">
            <TimePicker
              value={form.timeFrom}
              onChange={(value) => edit({ timeFrom: value })}
              aria-label={t('waitlist.form.from')}
            />
            <Text>–</Text>
            <TimePicker
              value={form.timeTo}
              onChange={(value) => edit({ timeTo: value })}
              aria-label={t('waitlist.form.to')}
            />
          </Group>
        )}
      </Chips>

      <Chips
        label={t('waitlist.form.until')}
        error={problems.includes('days') ? t('waitlist.form.daysWrong') : undefined}
      >
        <Chip.Group
          value={form.until}
          onChange={(value) => typeof value === 'string' && edit({ until: value })}
        >
          {WAIT_DAYS.map((days) => (
            <Chip key={days} value={addDays(today, days)}>
              {t(`waitlist.form.waits.${days}`)}
            </Chip>
          ))}
        </Chip.Group>
        <DatePickerInput
          aria-label={t('waitlist.form.untilDay')}
          value={form.until}
          onChange={(value) => value && edit({ until: value })}
          minDate={today}
          valueFormat="[do] DD.MM.YYYY"
          size="xs"
          w={140}
        />
      </Chips>

      <Textarea
        label={t('visitPanel.note')}
        placeholder={t('waitlist.form.notePlaceholder')}
        description={t('waitlist.form.noteHint')}
        value={form.note}
        onChange={(event) => edit({ note: event.currentTarget.value })}
        maxLength={NOTE_LENGTH}
        autosize
        minRows={1}
      />

      {/* The summary and the button stay in sight while the choices scroll. */}
      <Stack
        gap="xs"
        py="sm"
        style={{
          position: 'sticky',
          bottom: 0,
          zIndex: 2,
          background: 'var(--mantine-color-body)',
          borderTop: '1px solid var(--mantine-color-default-border)',
        }}
      >
        {service && (
          <Paper bg="brand.0" p="sm" radius="md">
            <Text size="sm" fw={600}>
              {t('waitlist.form.summary', {
                service: service.name,
                who: texts.who(form.people),
                when: texts.when(form.weekdays, timeFrom, timeTo),
                range: rangeText(form.from, form.until),
              })}
            </Text>
          </Paper>
        )}
        {error && <Alert color="red">{error}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onCancel}>
            {t('common.cancel')}
          </Button>
          <Button
            onClick={() => void save()}
            loading={saveClient.isPending || create.isPending || change.isPending}
          >
            {t(draft.entry ? 'common.save' : 'waitlist.form.save')}
          </Button>
        </Group>
      </Stack>
    </Stack>
  )
}

function Chips({ label, error, children }: { label: string; error?: string; children: ReactNode }) {
  return (
    <Input.Wrapper label={label} error={error} labelElement="div">
      <Group gap={6} mt={4} role="group" aria-label={label}>
        {children}
      </Group>
    </Input.Wrapper>
  )
}
