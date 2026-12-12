import {
  Alert,
  Anchor,
  Badge,
  Button,
  FileInput,
  Group,
  Paper,
  SimpleGrid,
  Stack,
  Table,
  Text,
  UnstyledButton,
} from '@mantine/core'
import { IconFileSpreadsheet, IconUpload } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { apiErrorMessages } from '../../../api/client'
import { useUploadDownload } from '../../../api/download'
import {
  getClientsImportNextVisitsCreateUrl,
  useClientsImportCreate,
  useClientsImportPreviewCreate,
} from '../../../api/generated/clients/clients'
import type {
  ClientImportKindEnum,
  ClientImportPreview,
  ClientImportReport,
  ClientImportRow,
} from '../../../api/generated/model'
import { formatDateTime } from '../../../lib/format'
import { useRefreshClients } from '../queries'
import {
  consentPairs,
  importableCount,
  isChangedField,
  KINDS,
  type KindFilter,
  rowsOfKind,
  SHOWN_ROWS,
} from './importRows'

const KIND_COLORS: Record<ClientImportKindEnum, string> = {
  new: 'brand',
  update: 'blue',
  same_phone: 'yellow',
  check: 'orange',
  skipped: 'gray',
}

type Loaded = { file: File; preview: ClientImportPreview; readAt: Date }

/** Ustawienia > Import: the Beautymanago client export, previewed before anything is saved. */
export function ClientImportPage() {
  const { t } = useTranslation()
  const [file, setFile] = useState<File | null>(null)
  const [loaded, setLoaded] = useState<Loaded>()
  const [report, setReport] = useState<ClientImportReport>()
  const preview = useClientsImportPreviewCreate({
    mutation: { meta: { errorHandledInline: true } },
  })
  const previewError = preview.error ? apiErrorMessages(preview.error) : undefined

  const restart = () => {
    setLoaded(undefined)
    setReport(undefined)
    setFile(null)
    preview.reset()
  }
  const read = (chosen: File) =>
    preview.mutate(
      { data: { file: chosen } },
      { onSuccess: (data) => setLoaded({ file: chosen, preview: data, readAt: new Date() }) },
    )

  if (report) {
    return (
      <Stack maw={720}>
        <Alert color="green" title={t('clients.import.done')}>
          {t('clients.import.report', { ...report })}
        </Alert>
        <Group>
          <Button component={Link} to="/clients">
            {t('clients.import.openClients')}
          </Button>
          <Button variant="default" onClick={restart}>
            {t('clients.import.another')}
          </Button>
        </Group>
      </Stack>
    )
  }

  if (loaded) {
    return <ImportPreview loaded={loaded} onOtherFile={restart} onDone={setReport} />
  }

  return (
    <Paper withBorder p="md" maw={640}>
      <Stack>
        <Text>{t('clients.import.intro')}</Text>
        {previewError && (
          <Alert color="red">
            {previewError.fields.file ?? previewError.message ?? t('errors.generic')}
          </Alert>
        )}
        <FileInput
          label={t('clients.import.file')}
          placeholder={t('clients.import.filePlaceholder')}
          accept=".xlsx,.csv,.tsv,.txt"
          leftSection={<IconFileSpreadsheet size={16} />}
          value={file}
          onChange={setFile}
          clearable
        />
        <Group justify="flex-end">
          <Button
            leftSection={<IconUpload size={16} />}
            disabled={!file}
            loading={preview.isPending}
            onClick={() => file && read(file)}
          >
            {t('clients.import.showPreview')}
          </Button>
        </Group>
      </Stack>
    </Paper>
  )
}

type PreviewProps = {
  loaded: Loaded
  onOtherFile: () => void
  onDone: (report: ClientImportReport) => void
}

function ImportPreview({ loaded, onOtherFile, onDone }: PreviewProps) {
  const { t } = useTranslation()
  const { file, preview, readAt } = loaded
  const [kind, setKind] = useState<KindFilter>('all')
  const [error, setError] = useState<string>()
  const refresh = useRefreshClients()
  const download = useUploadDownload()
  const importFile = useClientsImportCreate({ mutation: { meta: { errorHandledInline: true } } })
  const total = preview.rows.length
  const importable = importableCount(preview.counts)
  const shown = rowsOfKind(preview.rows, kind)

  const runImport = () => {
    setError(undefined)
    importFile.mutate(
      { data: { file } },
      {
        onSuccess: (result) => {
          void refresh()
          onDone(result)
        },
        onError: (problem) => {
          const messages = apiErrorMessages(problem)
          setError(
            messages.fields.file ??
              messages.message ??
              Object.values(messages.fields)[0] ??
              t('errors.generic'),
          )
        },
      },
    )
  }
  const downloadNextVisits = () => {
    const body = new FormData()
    body.append('file', file)
    download.mutate({ url: getClientsImportNextVisitsCreateUrl(), body })
  }
  const cards: { key: KindFilter; count: number }[] = [
    { key: 'all', count: total },
    ...KINDS.map((key) => ({ key, count: preview.counts[key] })),
  ]

  return (
    <Stack>
      <Text c="dimmed" maw={820}>
        {t('clients.import.intro')}
      </Text>
      <Paper withBorder p="sm">
        <Group wrap="nowrap">
          <IconFileSpreadsheet size={22} color="var(--mantine-color-brand-7)" />
          <Stack gap={0} style={{ flex: 1, minWidth: 0 }}>
            <Text fw={600} truncate>
              {file.name}
            </Text>
            <Text size="xs" c="dimmed">
              {t('clients.import.fileSummary', { count: total, date: formatDateTime(readAt) })}
            </Text>
          </Stack>
          <Button variant="default" onClick={onOtherFile}>
            {t('clients.import.otherFile')}
          </Button>
        </Group>
      </Paper>

      <SimpleGrid cols={{ base: 2, sm: 3, lg: 6 }}>
        {cards.map((card) => (
          <UnstyledButton
            key={card.key}
            onClick={() => setKind(card.key)}
            aria-pressed={kind === card.key}
          >
            <Paper
              withBorder
              p="sm"
              h="100%"
              style={{
                borderWidth: 2,
                borderColor: kind === card.key ? 'var(--mantine-color-brand-7)' : undefined,
              }}
            >
              <Text size="xs" c="dimmed">
                {t(`clients.import.cards.${card.key}.label`)}
              </Text>
              <Text
                fz={24}
                fw={700}
                c={card.key === 'check' || card.key === 'same_phone' ? 'orange.9' : undefined}
              >
                {card.count}
              </Text>
              <Text size="xs" c="dimmed">
                {t(`clients.import.cards.${card.key}.hint`)}
              </Text>
            </Paper>
          </UnstyledButton>
        ))}
      </SimpleGrid>

      <Paper withBorder style={{ overflowX: 'auto' }}>
        <Table verticalSpacing="sm" miw={900} striped={false}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('clients.import.columns.row')}</Table.Th>
              <Table.Th>{t('clients.import.columns.name')}</Table.Th>
              <Table.Th>{t('clients.import.columns.phone')}</Table.Th>
              <Table.Th>{t('clients.import.columns.consents')}</Table.Th>
              <Table.Th>{t('clients.import.columns.tags')}</Table.Th>
              <Table.Th>{t('clients.import.columns.notes')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {shown.slice(0, SHOWN_ROWS).map((row) => (
              <PreviewRow key={row.number} row={row} />
            ))}
          </Table.Tbody>
        </Table>
        {shown.length === 0 && (
          <Text c="dimmed" ta="center" py="lg">
            {t('clients.import.noRows')}
          </Text>
        )}
      </Paper>
      {shown.length > SHOWN_ROWS && (
        <Text size="xs" c="dimmed">
          {t('clients.import.shownOf', { shown: SHOWN_ROWS, count: shown.length })}
        </Text>
      )}

      {error && <Alert color="red">{error}</Alert>}
      <Paper withBorder p="md">
        <Group justify="space-between" align="center">
          <Stack gap={4} maw={720}>
            {preview.same_phone_rows > 0 && (
              <Text size="sm">
                {t('clients.import.samePhoneAfter', { count: preview.same_phone_rows })}
              </Text>
            )}
            {preview.next_visits > 0 && (
              <Text size="sm">
                {t('clients.import.nextVisits', { count: preview.next_visits })}{' '}
                <Anchor component="button" type="button" fz="sm" onClick={downloadNextVisits}>
                  {t('clients.import.nextVisitsDownload')}
                </Anchor>
              </Text>
            )}
          </Stack>
          <Button
            size="md"
            disabled={importable === 0}
            loading={importFile.isPending}
            onClick={runImport}
          >
            {t('clients.import.run', { count: importable })}
          </Button>
        </Group>
        {importFile.isPending && (
          <Text size="xs" c="dimmed" mt="xs">
            {t('clients.import.running')}
          </Text>
        )}
      </Paper>
    </Stack>
  )
}

function PreviewRow({ row }: { row: ClientImportRow }) {
  const { t } = useTranslation()
  const name = [row.first_name, row.last_name].filter(Boolean).join(' ')
  const consents = consentPairs(row.consents)
  const yesNo = (value: boolean) => (value ? t('clients.consents.yes') : t('clients.consents.no'))

  return (
    <Table.Tr>
      <Table.Td c="dimmed">{row.number}</Table.Td>
      <Table.Td>
        <Text size="xs" c="dimmed">
          {t('clients.import.fromFile', { value: row.source_name || '–' })}
        </Text>
        <Text fw={600}>{name || '–'}</Text>
      </Table.Td>
      <Table.Td style={{ whiteSpace: 'nowrap' }}>
        {row.source_phone && (
          <Text size="xs" c="dimmed">
            {t('clients.import.fromFile', { value: row.source_phone })}
          </Text>
        )}
        {row.phone || (
          <Text span c="dimmed">
            {t('clients.noPhone')}
          </Text>
        )}
      </Table.Td>
      <Table.Td>
        {consents
          ? [
              `${yesNo(consents.notifications[0])} / ${yesNo(consents.notifications[1])}`,
              consents.marketing &&
                t('clients.import.marketing', {
                  sms: yesNo(consents.marketing[0]),
                  email: yesNo(consents.marketing[1]),
                }),
            ]
              .filter(Boolean)
              .join(' · ')
          : '–'}
      </Table.Td>
      <Table.Td>{row.tags.join(', ') || '–'}</Table.Td>
      <Table.Td>
        <Badge color={KIND_COLORS[row.kind]} variant="light">
          {t(`clients.import.kinds.${row.kind}`)}
        </Badge>
        <Stack gap={0} mt={4}>
          {row.kind === 'update' && (
            <Text size="xs" c="dimmed">
              {row.changed_fields.length
                ? t('clients.import.updates', {
                    code: row.external_id,
                    fields: row.changed_fields
                      .map((field) =>
                        isChangedField(field) ? t(`clients.import.fields.${field}`) : field,
                      )
                      .join(', '),
                  })
                : t('clients.import.unchanged', { code: row.external_id })}
            </Text>
          )}
          {row.issues.map((issue, index) => (
            <Text key={index} size="xs" c="dimmed">
              {issue.code === 'same_phone'
                ? issue.row
                  ? t('clients.import.issues.same_phone_row', { row: issue.row })
                  : t('clients.import.issues.same_phone_client', { name: issue.name })
                : t(`clients.import.issues.${issue.code}`, {
                    name: issue.name,
                    phone: row.source_phone,
                  })}
            </Text>
          ))}
        </Stack>
      </Table.Td>
    </Table.Tr>
  )
}
