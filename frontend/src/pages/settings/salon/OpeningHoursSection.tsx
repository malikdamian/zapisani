import { Alert, Button, Group, Loader, Stack, Switch, Text } from '@mantine/core'
import { TimePicker } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import type { OpeningHours } from '../../../api/generated/model'
import {
  getSchedulingOpeningHoursListQueryKey,
  schedulingOpeningHoursPartialUpdate,
  useSchedulingOpeningHoursList,
} from '../../../api/generated/scheduling/scheduling'
import { UnsavedGuard } from '../../../components/UnsavedGuard'
import { formatWeekday } from '../../../lib/format'
import { dayChanges, dayError, type DayForm, toDayForms } from './hours'
import { LoadFailed, Section } from './Section'

export function OpeningHoursSection() {
  const { t } = useTranslation()
  const hours = useSchedulingOpeningHoursList()

  return (
    <Section title={t('salon.hours.title')} description={t('salon.hours.description')}>
      {hours.isError ? (
        <LoadFailed onRetry={() => void hours.refetch()} />
      ) : hours.data ? (
        // A new key after a save starts the form again from the saved hours.
        <OpeningHoursForm key={JSON.stringify(hours.data)} rows={hours.data} />
      ) : (
        <Loader size="sm" />
      )}
    </Section>
  )
}

function OpeningHoursForm({ rows }: { rows: OpeningHours[] }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const saved = useMemo(() => toDayForms(rows), [rows])
  const [days, setDays] = useState(saved)
  const [showErrors, setShowErrors] = useState(false)
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState<string>()
  const changes = dayChanges(saved, days)
  const errors = days.map(dayError)

  const change = (id: number, values: Partial<DayForm>) =>
    setDays((current) => current.map((day) => (day.id === id ? { ...day, ...values } : day)))

  const save = async () => {
    setShowErrors(true)
    if (errors.some(Boolean)) return
    setSaving(true)
    setFormError(undefined)
    try {
      await Promise.all(
        changes.map(({ id, data }) => schedulingOpeningHoursPartialUpdate(id, data)),
      )
      notifications.show({ color: 'green', message: t('salon.hours.saved') })
    } catch (error) {
      const messages = apiErrorMessages(error)
      setFormError(messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'))
    } finally {
      setSaving(false)
      void queryClient.invalidateQueries({ queryKey: getSchedulingOpeningHoursListQueryKey() })
    }
  }

  return (
    <Stack gap="xs">
      <UnsavedGuard when={changes.length > 0 && !saving} />
      {formError && <Alert color="red">{formError}</Alert>}
      {days.map((day, index) => {
        const weekday = formatWeekday(day.weekday)
        const error = showErrors ? errors[index] : undefined
        return (
          <Stack key={day.id} gap={4}>
            <Group gap="sm" wrap="wrap" mih={36}>
              <Text w={120} tt="capitalize">
                {weekday}
              </Text>
              <Switch
                checked={day.open}
                onChange={(event) => change(day.id, { open: event.currentTarget.checked })}
                aria-label={t('salon.hours.openOn', { day: weekday })}
              />
              {day.open ? (
                <Group gap="xs" wrap="nowrap">
                  <TimePicker
                    value={day.opensAt}
                    onChange={(value) => change(day.id, { opensAt: value })}
                    aria-label={t('salon.hours.opensAt', { day: weekday })}
                    error={Boolean(error)}
                  />
                  <Text c="dimmed">{t('salon.hours.separator')}</Text>
                  <TimePicker
                    value={day.closesAt}
                    onChange={(value) => change(day.id, { closesAt: value })}
                    aria-label={t('salon.hours.closesAt', { day: weekday })}
                    error={Boolean(error)}
                  />
                </Group>
              ) : (
                <Text c="dimmed">{t('salon.hours.closed')}</Text>
              )}
            </Group>
            {error && (
              <Text c="red" size="sm">
                {t(`salon.hours.errors.${error}`)}
              </Text>
            )}
          </Stack>
        )
      })}
      <Group justify="flex-end" mt="sm">
        {changes.length > 0 && (
          <Text size="sm" c="orange.8" mr="auto">
            {t('common.unsaved')}
          </Text>
        )}
        <Button
          variant="default"
          disabled={!changes.length || saving}
          onClick={() => {
            setDays(saved)
            setShowErrors(false)
          }}
        >
          {t('common.cancel')}
        </Button>
        <Button onClick={() => void save()} loading={saving} disabled={!changes.length}>
          {t('common.save')}
        </Button>
      </Group>
    </Stack>
  )
}
