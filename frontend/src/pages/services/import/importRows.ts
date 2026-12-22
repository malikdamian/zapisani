import type {
  ImportIssueEnum,
  PriceImportRow,
  PriceImportServiceRequest,
} from '../../../api/generated/model'

export const ROW_FILTERS = [
  'all',
  'new',
  'update',
  'unchanged',
  'attention',
  'duplicate',
  'skipped',
] as const
export type RowFilter = (typeof ROW_FILTERS)[number]

const STATION_ISSUES: readonly ImportIssueEnum[] = ['no_station', 'unknown_station']

/** Rows that will be imported but have something to check (no station, price 0 and so on). */
export function needsAttention(row: PriceImportRow): boolean {
  return (row.status === 'new' || row.status === 'update') && row.issues.length > 0
}

/** Rows that can be ticked; importing an unchanged one would do nothing. */
export function importable(row: PriceImportRow): boolean {
  return row.status !== 'skipped' && row.status !== 'unchanged'
}

/** Rows whose station the person picks in the preview. */
export function needsStation(row: PriceImportRow): boolean {
  return importable(row) && row.issues.some((issue) => STATION_ISSUES.includes(issue))
}

export function matchesFilter(row: PriceImportRow, filter: RowFilter): boolean {
  if (filter === 'all') return true
  if (filter === 'attention') return needsAttention(row)
  return row.status === filter
}

export function filterCounts(rows: readonly PriceImportRow[]): Record<RowFilter, number> {
  return Object.fromEntries(
    ROW_FILTERS.map((filter) => [filter, rows.filter((row) => matchesFilter(row, filter)).length]),
  ) as Record<RowFilter, number>
}

/** Only new services are ticked: a changed one would overwrite edits made here (FIX-9). */
export function defaultSelection(rows: readonly PriceImportRow[]): Set<number> {
  return new Set(rows.filter((row) => row.status === 'new').map((row) => row.number))
}

/** How many ticked rows there are of each kind, for the import button. */
export function selectionCounts(rows: readonly PriceImportRow[], selected: ReadonlySet<number>) {
  const ticked = (status: PriceImportRow['status']) =>
    rows.filter((row) => row.status === status && selected.has(row.number)).length
  return { new: ticked('new'), update: ticked('update'), duplicate: ticked('duplicate') }
}

/** The station of a row: the one picked in the preview, otherwise the one from the file. */
export function rowStation(row: PriceImportRow, picked: ReadonlyMap<number, number | null>) {
  return picked.has(row.number) ? (picked.get(row.number) ?? null) : row.resource_type
}

export function requestRows(
  rows: readonly PriceImportRow[],
  selected: ReadonlySet<number>,
  picked: ReadonlyMap<number, number | null>,
): PriceImportServiceRequest[] {
  return rows
    .filter((row) => selected.has(row.number))
    .map((row) => ({
      external_id: row.external_id,
      category: row.category,
      name: row.name,
      duration_minutes: row.duration_minutes,
      price: row.price,
      price_max: row.price_max,
      vat_rate: row.vat_rate,
      resource_type: rowStation(row, picked),
      description: row.description,
      is_online_bookable: row.is_online_bookable,
    }))
}
