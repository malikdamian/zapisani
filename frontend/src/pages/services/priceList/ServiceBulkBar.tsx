import { Alert, Button, Group, Modal, Paper, Select, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import type { Service, StationType } from '../../../api/generated/model'
import { useServicesBulkCreate } from '../../../api/generated/services/services'
import {
  type BulkChoice,
  bulkChanges,
  MAX_RETURN_WEEKS,
  NO_INTERVAL,
  NO_STATION,
  UNCHANGED,
} from './priceList'
import { useRefreshPriceList } from './queries'

type Props = {
  selected: readonly Service[]
  stationTypes: readonly StationType[]
  onClear: () => void
}

const NOTHING: BulkChoice = {
  vat: UNCHANGED,
  consent: UNCHANGED,
  station: UNCHANGED,
  returnWeeks: UNCHANGED,
  online: UNCHANGED,
}

const WEEKS = Array.from({ length: MAX_RETURN_WEEKS }, (_, index) => index + 1)

/** One change of VAT, consent, station type, return interval or online booking for the selected
 * services (FIX-8, ONL-3). */
export function ServiceBulkBar({ selected, stationTypes, onClear }: Props) {
  const { t } = useTranslation()
  const refresh = useRefreshPriceList()
  const [opened, setOpened] = useState(false)
  const [choice, setChoice] = useState<BulkChoice>(NOTHING)
  const [error, setError] = useState<string>()
  const save = useServicesBulkCreate({ mutation: { meta: { errorHandledInline: true } } })
  const count = selected.length
  const withoutLength = selected.filter((service) => !service.duration_minutes).length
  const changes = bulkChanges(choice)
  const unchanged = { value: UNCHANGED, label: t('services.bulk.unchanged') }
  const choose = (field: keyof BulkChoice) => (value: string | null) =>
    setChoice({ ...choice, [field]: value ?? UNCHANGED })

  const submit = () => {
    if (!changes) return
    setError(undefined)
    save.mutate(
      { data: { ids: selected.map((service) => service.id), ...changes } },
      {
        onSuccess: () => {
          notifications.show({ color: 'green', message: t('services.bulk.saved', { count }) })
          void refresh()
          setOpened(false)
          onClear()
        },
        onError: (problem) => {
          const messages = apiErrorMessages(problem)
          setError(messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'))
        },
      },
    )
  }

  return (
    <Paper
      withBorder
      p="xs"
      bg="var(--mantine-color-brand-0)"
      // In sight while services further down the list are being ticked.
      style={{ position: 'sticky', top: 'var(--app-shell-header-height, 0)', zIndex: 3 }}
    >
      <Group justify="space-between">
        <Text size="sm" fw={600}>
          {t('services.bulk.selected', { count })}
        </Text>
        <Group gap="xs">
          <Button
            size="xs"
            onClick={() => {
              setChoice(NOTHING)
              setError(undefined)
              setOpened(true)
            }}
          >
            {t('services.bulk.change')}
          </Button>
          <Button size="xs" variant="subtle" onClick={onClear}>
            {t('services.bulk.clear')}
          </Button>
        </Group>
      </Group>

      <Modal opened={opened} onClose={() => setOpened(false)} title={t('services.bulk.title')}>
        <Stack>
          <Text size="sm" c="dimmed">
            {t('services.bulk.hint')}
          </Text>
          <Select
            label={t('services.form.vatRate')}
            data={[unchanged, { value: '23', label: '23%' }, { value: '8', label: '8%' }]}
            value={choice.vat}
            onChange={choose('vat')}
            allowDeselect={false}
          />
          <Select
            label={t('services.form.consent')}
            data={[
              unchanged,
              { value: 'yes', label: t('services.bulk.yes') },
              { value: 'no', label: t('services.bulk.no') },
            ]}
            value={choice.consent}
            onChange={choose('consent')}
            allowDeselect={false}
          />
          <Select
            label={t('services.form.station')}
            data={[
              unchanged,
              { value: NO_STATION, label: t('services.form.noStation') },
              ...stationTypes
                .filter((type) => !type.is_archived)
                .map((type) => ({ value: String(type.id), label: type.name })),
            ]}
            value={choice.station}
            onChange={choose('station')}
            allowDeselect={false}
          />
          <Select
            label={t('services.form.returnWeeks')}
            data={[
              unchanged,
              { value: NO_INTERVAL, label: t('services.bulk.noInterval') },
              ...WEEKS.map((weeks) => ({
                value: String(weeks),
                label: t('services.bulk.weeks', { count: weeks }),
              })),
            ]}
            value={choice.returnWeeks}
            onChange={choose('returnWeeks')}
            allowDeselect={false}
            searchable
          />
          <Select
            label={t('services.form.online')}
            data={[
              unchanged,
              { value: 'yes', label: t('services.bulk.yes') },
              { value: 'no', label: t('services.bulk.no') },
            ]}
            value={choice.online}
            onChange={choose('online')}
            allowDeselect={false}
          />
          {choice.online === 'yes' && withoutLength > 0 && (
            <Text size="sm" c="orange.8">
              {t('services.bulk.withoutLength', { count: withoutLength })}
            </Text>
          )}
          {error && <Alert color="red">{error}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setOpened(false)}>
              {t('common.cancel')}
            </Button>
            <Button onClick={submit} disabled={!changes} loading={save.isPending}>
              {t('services.bulk.submit', { count })}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Paper>
  )
}
