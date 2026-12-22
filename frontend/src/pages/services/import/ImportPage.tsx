import {
  Alert,
  Badge,
  Button,
  Checkbox,
  FileInput,
  Group,
  Paper,
  SegmentedControl,
  Select,
  Stack,
  Table,
  Text,
} from '@mantine/core'
import { IconFileSpreadsheet, IconUpload } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { apiErrorMessages } from '../../../api/client'
import type {
  PriceImportChange,
  PriceImportReport,
  PriceImportRow,
  StationType,
} from '../../../api/generated/model'
import {
  useServicesImportCreate,
  useServicesImportPreviewCreate,
} from '../../../api/generated/services/services'
import { useStationsTypesList } from '../../../api/generated/stations/stations'
import { formatDuration, formatPrice } from '../../../lib/format'
import { useRefreshPriceList } from '../priceList/queries'
import { servicesTabs } from '../tabs'
import {
  defaultSelection,
  filterCounts,
  importable,
  matchesFilter,
  needsAttention,
  needsStation,
  requestRows,
  ROW_FILTERS,
  type RowFilter,
  rowStation,
  selectionCounts,
} from './importRows'

const STATUS_COLORS: Record<PriceImportRow['status'], string> = {
  new: 'green',
  update: 'blue',
  unchanged: 'gray',
  duplicate: 'gray',
  skipped: 'gray',
}

/** Usługi > Import: the Beautymanago price list, previewed before anything is saved. */
export function ImportPage() {
  const { t } = useTranslation()
  const [file, setFile] = useState<File | null>(null)
  const [rows, setRows] = useState<PriceImportRow[]>()
  const [report, setReport] = useState<PriceImportReport & { skipped: number }>()
  const preview = useServicesImportPreviewCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (data) => setRows(data.rows),
    },
  })
  const previewError = preview.error ? apiErrorMessages(preview.error) : undefined

  const restart = () => {
    setRows(undefined)
    setReport(undefined)
    setFile(null)
    preview.reset()
  }

  if (report) {
    return (
      <Stack>
        <Alert color="green" title={t('services.import.done')}>
          {t('services.import.report', { ...report })}
        </Alert>
        <Group>
          <Button component={Link} to={servicesTabs.priceList.path}>
            {t('services.import.openPriceList')}
          </Button>
          <Button variant="default" onClick={restart}>
            {t('services.import.another')}
          </Button>
        </Group>
      </Stack>
    )
  }

  if (rows) {
    return (
      <ImportPreview
        rows={rows}
        onCancel={restart}
        onDone={(result, skipped) => setReport({ ...result, skipped })}
      />
    )
  }

  return (
    <Paper withBorder p="md" maw={560}>
      <Stack>
        <Text>{t('services.import.intro')}</Text>
        {previewError && (
          <Alert color="red">
            {previewError.fields.file ?? previewError.message ?? t('errors.generic')}
          </Alert>
        )}
        <FileInput
          label={t('services.import.file')}
          placeholder={t('services.import.filePlaceholder')}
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
            onClick={() => file && preview.mutate({ data: { file } })}
          >
            {t('services.import.showPreview')}
          </Button>
        </Group>
      </Stack>
    </Paper>
  )
}

type PreviewProps = {
  rows: PriceImportRow[]
  onCancel: () => void
  onDone: (report: PriceImportReport, skipped: number) => void
}

function ImportPreview({ rows, onCancel, onDone }: PreviewProps) {
  const { t } = useTranslation()
  const refresh = useRefreshPriceList()
  const stationTypes = useStationsTypesList()
  const [filter, setFilter] = useState<RowFilter>('all')
  const [selected, setSelected] = useState(() => defaultSelection(rows))
  const [picked, setPicked] = useState<ReadonlyMap<number, number | null>>(new Map())
  const [bulkStation, setBulkStation] = useState<string | null>(null)
  const [error, setError] = useState<string>()
  const save = useServicesImportCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (report) => {
        void refresh()
        onDone(report, rows.length - selected.size)
      },
      onError: (failure) => {
        const messages = apiErrorMessages(failure)
        setError(messages.fields.rows ?? messages.message ?? t('errors.generic'))
      },
    },
  })

  const types = (stationTypes.data ?? []).filter((type) => !type.is_archived)
  const counts = filterCounts(rows)
  const shown = rows.filter((row) => matchesFilter(row, filter))
  const shownSelectable = shown.filter(importable)
  const allShownSelected = shownSelectable.every((row) => selected.has(row.number))
  const ticked = selectionCounts(rows, selected)
  const submitParts = (['new', 'update', 'duplicate'] as const)
    .filter((kind) => ticked[kind] > 0)
    .map((kind) => t(`services.import.submitParts.${kind}`, { count: ticked[kind] }))
  const flaggedSelected = shown.filter((row) => needsStation(row) && selected.has(row.number))

  const toggle = (numbers: number[], value: boolean) =>
    setSelected((current) => {
      const next = new Set(current)
      for (const number of numbers) {
        if (value) next.add(number)
        else next.delete(number)
      }
      return next
    })
  const pick = (numbers: number[], station: number | null) =>
    setPicked((current) => {
      const next = new Map(current)
      for (const number of numbers) next.set(number, station)
      return next
    })

  return (
    <Stack>
      {error && <Alert color="red">{error}</Alert>}
      <Text size="sm" c="dimmed">
        {t(
          counts.new === 0 && counts.update === 0
            ? 'services.import.nothingNew'
            : counts.update > 0
              ? 'services.import.changedHint'
              : 'services.import.newHint',
        )}
      </Text>
      <Group justify="space-between" align="flex-end">
        <SegmentedControl
          value={filter}
          onChange={(value) => setFilter(value as RowFilter)}
          data={ROW_FILTERS.map((value) => ({
            value,
            label: `${t(`services.import.filters.${value}`)} (${counts[value]})`,
          }))}
        />
        {types.length > 0 && flaggedSelected.length > 0 && (
          <Group gap="xs" align="flex-end">
            <Select
              label={t('services.import.bulkStation', { count: flaggedSelected.length })}
              data={stationOptions(types)}
              value={bulkStation}
              onChange={setBulkStation}
              w={220}
            />
            <Button
              variant="default"
              disabled={!bulkStation}
              onClick={() =>
                pick(
                  flaggedSelected.map((row) => row.number),
                  Number(bulkStation),
                )
              }
            >
              {t('services.import.applyStation')}
            </Button>
          </Group>
        )}
      </Group>

      <Table.ScrollContainer minWidth={960}>
        <Table verticalSpacing={6}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th w={40}>
                <Checkbox
                  aria-label={t('services.import.selectShown')}
                  checked={shownSelectable.length > 0 && allShownSelected}
                  indeterminate={
                    !allShownSelected && shownSelectable.some((row) => selected.has(row.number))
                  }
                  onChange={(event) =>
                    toggle(
                      shownSelectable.map((row) => row.number),
                      event.currentTarget.checked,
                    )
                  }
                />
              </Table.Th>
              <Table.Th>{t('services.import.columns.row')}</Table.Th>
              <Table.Th>{t('services.import.columns.status')}</Table.Th>
              <Table.Th>{t('services.import.columns.category')}</Table.Th>
              <Table.Th>{t('services.import.columns.name')}</Table.Th>
              <Table.Th>{t('services.import.columns.duration')}</Table.Th>
              <Table.Th ta="right">{t('services.import.columns.price')}</Table.Th>
              <Table.Th>{t('services.import.columns.station')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {shown.map((row) => (
              <ImportRowView
                key={row.number}
                row={row}
                selected={selected.has(row.number)}
                onSelect={(value) => toggle([row.number], value)}
                station={rowStation(row, picked)}
                onStation={(station) => pick([row.number], station)}
                types={types}
              />
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {shown.length === 0 && <Text c="dimmed">{t('services.import.noRows')}</Text>}

      <Group justify="flex-end">
        <Button variant="default" onClick={onCancel}>
          {t('services.import.another')}
        </Button>
        <Button
          disabled={selected.size === 0}
          loading={save.isPending}
          onClick={() => {
            setError(undefined)
            save.mutate({ data: { rows: requestRows(rows, selected, picked) } })
          }}
        >
          {submitParts.length
            ? t('services.import.submit', { what: submitParts.join(', ') })
            : t('services.import.submitNothing')}
        </Button>
      </Group>
    </Stack>
  )
}

function stationOptions(types: readonly StationType[]) {
  return types.map((type) => ({ value: String(type.id), label: type.name }))
}

/** "Cena: 100 zł → 120 zł": what the file would overwrite in the service. */
function ChangeLine({ change }: { change: PriceImportChange }) {
  const { t } = useTranslation()
  const text = (value: string | null) => {
    if (value === null) return '–'
    switch (change.field) {
      case 'price':
      case 'price_max':
        return formatPrice(value)
      case 'duration_minutes':
        return formatDuration(Number(value))
      case 'vat_rate':
        return `${value}%`
      case 'is_online_bookable':
        return t(value === 'true' ? 'services.bulk.yes' : 'services.bulk.no')
      default:
        return value
    }
  }
  return (
    <Text size="xs" c="blue.8" lineClamp={2}>
      {t(`services.import.changes.${change.field}`)}: {text(change.before)} → {text(change.after)}
    </Text>
  )
}

type RowProps = {
  row: PriceImportRow
  selected: boolean
  onSelect: (value: boolean) => void
  station: number | null
  onStation: (station: number | null) => void
  types: readonly StationType[]
}

function ImportRowView({ row, selected, onSelect, station, onStation, types }: RowProps) {
  const { t } = useTranslation()
  const stationName = types.find((type) => type.id === station)?.name
  const attention = needsAttention(row)

  return (
    <Table.Tr
      bg={attention ? 'var(--mantine-color-yellow-light)' : undefined}
      style={{ opacity: row.status === 'new' || row.status === 'update' ? 1 : 0.7 }}
    >
      <Table.Td>
        <Checkbox
          aria-label={t('services.import.select', { number: row.number })}
          checked={selected}
          disabled={!importable(row)}
          onChange={(event) => onSelect(event.currentTarget.checked)}
        />
      </Table.Td>
      <Table.Td c="dimmed">{row.number}</Table.Td>
      <Table.Td>
        <Badge variant="light" color={STATUS_COLORS[row.status]}>
          {row.duplicate_of
            ? t('services.import.duplicateOf', { number: row.duplicate_of })
            : t(`services.import.status.${row.status}`)}
        </Badge>
      </Table.Td>
      <Table.Td>{row.category}</Table.Td>
      <Table.Td>
        <Text size="sm">{row.name || '–'}</Text>
        {row.changes.map((change) => (
          <ChangeLine key={change.field} change={change} />
        ))}
        {row.issues.length > 0 && (
          <Group gap={4} mt={2}>
            {row.issues.map((issue) => (
              <Badge
                key={issue}
                size="xs"
                variant="light"
                color={row.status === 'skipped' ? 'gray' : 'yellow'}
              >
                {t(`services.import.issues.${issue}`)}
              </Badge>
            ))}
          </Group>
        )}
        {row.dropped_note && (
          <Text size="xs" c="dimmed" td="line-through" title={t('services.import.droppedNote')}>
            {row.dropped_note}
          </Text>
        )}
      </Table.Td>
      <Table.Td style={{ whiteSpace: 'nowrap' }}>
        {row.duration_minutes ? formatDuration(row.duration_minutes) : '–'}
      </Table.Td>
      <Table.Td ta="right" style={{ whiteSpace: 'nowrap' }}>
        {formatPrice(row.price, row.price_max)}
      </Table.Td>
      <Table.Td>
        {needsStation(row) && types.length > 0 ? (
          <Select
            aria-label={t('services.import.station', { name: row.name })}
            placeholder={row.station || t('services.import.noStation')}
            data={stationOptions(types)}
            value={station === null ? null : String(station)}
            onChange={(value) => onStation(value ? Number(value) : null)}
            clearable
            size="xs"
            w={200}
          />
        ) : (
          (stationName ?? row.station)
        )}
      </Table.Td>
    </Table.Tr>
  )
}
