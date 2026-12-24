import {
  Alert,
  Button,
  Group,
  Input,
  Paper,
  Stack,
  TagsInput,
  Text,
  Textarea,
  TextInput,
  Title,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconBulb, IconCopy, IconHistory } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError, apiErrorMessages } from '../../../api/client'
import type { ItemRecords, TreatmentRecord } from '../../../api/generated/model'
import {
  useTreatmentRecordsCreate,
  useTreatmentRecordsHistoryList,
  useTreatmentRecordsPartialUpdate,
  useTreatmentRecordsProductsList,
} from '../../../api/generated/treatment-records/treatment-records'
import { HistoryDrawer } from '../../../components/HistoryDrawer'
import { UnsavedGuard } from '../../../components/UnsavedGuard'
import { formatDate } from '../../../lib/format'
import { EarlierRecords } from './EarlierRecords'
import {
  copySettings,
  matchField,
  orderEarlier,
  REACTIONS,
  recordRequest,
  startForm,
  valuesOf,
} from './record'
import { RecordFields } from './RecordFields'

type Props = { row: ItemRecords; client: string; closed: boolean }

/** The record of one service. Mount it with a key per service. */
export function RecordEditor({ row, client, closed }: Props) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  // The record the form started from: a refetch must not change it under someone's typing.
  const [saved, setSaved] = useState<TreatmentRecord | null>(row.record)
  const [form, setForm] = useState(() => startForm(row))
  const [untouched, setUntouched] = useState(form)
  const [conflict, setConflict] = useState<TreatmentRecord>()
  const [historyOpened, historyState] = useDisclosure()
  const products = useTreatmentRecordsProductsList()
  const history = useTreatmentRecordsHistoryList(saved?.id ?? 0, {
    query: { enabled: historyOpened && saved !== null },
  })

  const open = (record: TreatmentRecord) => {
    const next = startForm({ ...row, record })
    setSaved(record)
    setForm(next)
    setUntouched(next)
    setConflict(undefined)
  }
  const mutation = {
    meta: { errorHandledInline: true },
    onSuccess: (record: TreatmentRecord) => {
      open(record)
      notifications.show({ color: 'green', message: t('treatment.saved') })
      void queryClient.invalidateQueries({
        predicate: ({ queryKey }) => String(queryKey[0]).startsWith('/api/treatment-records/'),
      })
    },
    onError: (problem: ApiError) => {
      if (problem.status === 409) setConflict(problem.data as TreatmentRecord)
    },
  }
  const create = useTreatmentRecordsCreate({ mutation })
  const update = useTreatmentRecordsPartialUpdate({ mutation })
  const failure = saved ? update.error : create.error
  const messages = apiErrorMessages(failure?.status === 409 ? null : failure)
  const problem =
    messages.message ??
    (failure && failure.status !== 409 && Object.keys(messages.fields).length === 0
      ? t('errors.generic')
      : undefined)

  const area = matchField(row.blocks)
  const earlier = orderEarlier(row, area && form.values[area.id])
  const previous = earlier.at(0)
  const areas = area
    ? [...new Set(row.earlier.flatMap((record) => valuesOf(record)[area.id] ?? []))]
    : []
  const dirty = JSON.stringify(form) !== JSON.stringify(untouched)
  const set = (change: Partial<typeof form>) => setForm((current) => ({ ...current, ...change }))
  const save = () => {
    if (saved) {
      update.mutate({ id: saved.id, data: { version: saved.version, ...recordRequest(form) } })
    } else {
      create.mutate({
        data: { item: row.item, form_version: row.form_version, ...recordRequest(form) },
      })
    }
  }

  return (
    <Group align="flex-start" gap="md" wrap="wrap">
      <Paper withBorder radius="md" p="md" style={{ flex: '1 1 460px', minWidth: 0 }}>
        <form
          noValidate
          onSubmit={(event) => {
            event.preventDefault()
            save()
          }}
        >
          <Stack>
            {previous?.next_time && (
              <Alert color="blue" variant="light" icon={<IconBulb size={16} />}>
                <strong>{t('treatment.forToday', { day: formatDate(previous.starts_at) })}:</strong>{' '}
                {previous.next_time}
              </Alert>
            )}
            {row.blocks.length > 0 && (
              <>
                <Group justify="space-between">
                  <Title order={2} size="h5">
                    {t('treatment.settings')}
                  </Title>
                  {previous && previous.values.length > 0 && !closed && (
                    <Button
                      variant="default"
                      leftSection={<IconCopy size={16} />}
                      onClick={() =>
                        set({ values: copySettings(row.blocks, form.values, previous) })
                      }
                    >
                      {t('treatment.copy')}
                    </Button>
                  )}
                </Group>
                <RecordFields
                  blocks={row.blocks}
                  values={form.values}
                  onChange={(values) => set({ values })}
                  previous={previous}
                  areas={areas}
                  errors={messages.fields}
                />
              </>
            )}
            <TagsInput
              label={t('treatment.products')}
              placeholder={form.products.length ? undefined : t('treatment.productsPlaceholder')}
              data={products.data ?? []}
              value={form.products}
              onChange={(value) => set({ products: value })}
              error={messages.fields.products}
            />
            <Input.Wrapper label={t('treatment.reaction')} labelElement="div">
              <Group gap="xs" role="group" aria-label={t('treatment.reaction')}>
                {REACTIONS.map((reaction) => {
                  const on = form.reaction === reaction
                  return (
                    <Button
                      key={reaction}
                      variant={on ? 'light' : 'default'}
                      radius="xl"
                      aria-pressed={on}
                      onClick={() => set({ reaction: on ? '' : reaction })}
                    >
                      {t(`treatment.reactions.${reaction}`)}
                    </Button>
                  )
                })}
              </Group>
            </Input.Wrapper>
            <Textarea
              label={t('treatment.notes')}
              autosize
              minRows={2}
              maxLength={2000}
              value={form.notes}
              onChange={(event) => set({ notes: event.currentTarget.value })}
              error={messages.fields.notes}
            />
            <TextInput
              label={t('treatment.nextTime')}
              description={t('treatment.nextTimeHint')}
              autoComplete="off"
              maxLength={500}
              value={form.nextTime}
              onChange={(event) => set({ nextTime: event.currentTarget.value })}
              error={messages.fields.next_time}
            />
            {conflict && (
              <Alert color="orange" role="alert">
                <Stack gap="xs" align="flex-start">
                  <Text size="sm">{t('treatment.conflict')}</Text>
                  <Button variant="default" size="xs" onClick={() => open(conflict)}>
                    {t('treatment.showSaved')}
                  </Button>
                </Stack>
              </Alert>
            )}
            {problem && (
              <Alert color="red" role="alert">
                {problem}
              </Alert>
            )}
            {closed && !saved && <Alert color="gray">{t('treatment.closed')}</Alert>}
            <Group>
              <Button
                type="submit"
                size="md"
                disabled={(closed && !saved) || Boolean(conflict) || !dirty}
                loading={create.isPending || update.isPending}
              >
                {t('common.save')}
              </Button>
              {saved && (
                <Button
                  variant="default"
                  size="md"
                  leftSection={<IconHistory size={16} />}
                  onClick={historyState.open}
                >
                  {t('history.title')}
                </Button>
              )}
              {dirty && (
                <Text size="sm" c="dimmed">
                  {t('common.unsaved')}
                </Text>
              )}
            </Group>
          </Stack>
        </form>
      </Paper>
      <EarlierRecords records={earlier} />
      <UnsavedGuard when={dirty} search />
      <HistoryDrawer
        opened={historyOpened}
        onClose={historyState.close}
        subject={`${client}, ${row.service}`}
        history={history}
      />
    </Group>
  )
}
