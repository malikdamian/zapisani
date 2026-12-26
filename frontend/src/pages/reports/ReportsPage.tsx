import {
  ActionIcon,
  Alert,
  Box,
  Button,
  Center,
  Group,
  Loader,
  Paper,
  SegmentedControl,
  Stack,
  Table,
  Text,
  Title,
  UnstyledButton,
} from '@mantine/core'
import { IconChevronLeft, IconChevronRight, IconDownload } from '@tabler/icons-react'
import { keepPreviousData } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useDownload } from '../../api/download'
import type {
  ReportsExportRetrieveReport,
  ReportPeriodEnum,
  SaleMethodEnum,
  SourceTotal,
} from '../../api/generated/model'
import {
  getReportsExportRetrieveUrl,
  useReportsLastMonthRetrieve,
  useReportsPaymentsRetrieve,
  useReportsPeopleRetrieve,
  useReportsServicesRetrieve,
  useReportsSourcesRetrieve,
} from '../../api/generated/reports/reports'
import { useCurrentUser } from '../../auth/useMe'
import { formatMoney, formatMonth, formatPercent } from '../../lib/format'
import { fromCents, toCents } from '../../lib/money'
import { today } from '../finance/recurring/schedule'
import { serviceLines, share, shiftPeriod } from './reports'

type Query = { period: ReportPeriodEnum; date: string }
type ReportProps = { query: Query; onQuery: (query: Query) => void }
const KINDS: readonly ReportsExportRetrieveReport[] = ['people', 'services', 'payments', 'sources']

/** Raporty (REP-1, mockup "Raporty"): people, services, payments with VAT and visits by source for
 * a month or a year, each as an XLSX file too. */
export function ReportsPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const download = useDownload()
  const [kind, setKind] = useState<ReportsExportRetrieveReport>('people')
  // Reports usually look at a finished month, so the page opens on the month before.
  const [query, setQuery] = useState<Query>(() => ({
    period: 'month',
    date: shiftPeriod(today(), 'month', -1),
  }))
  const canExport = me.permissions.includes('export_data')
  const label =
    query.period === 'year'
      ? t('reports.year', { year: query.date.slice(0, 4) })
      : formatMonth(query.date.slice(0, 7))

  return (
    <Stack>
      <Group justify="space-between" wrap="wrap">
        <Title order={1} size="h2">
          {t('modules.reports')}
        </Title>
        {canExport && (
          <Button
            variant="default"
            leftSection={<IconDownload size={16} />}
            loading={download.isPending}
            onClick={() => download.mutate(getReportsExportRetrieveUrl({ ...query, report: kind }))}
          >
            {t('reports.export')}
          </Button>
        )}
      </Group>
      <Group gap="sm" wrap="wrap">
        <Box maw="100%" style={{ overflowX: 'auto' }}>
          <SegmentedControl
            value={kind}
            onChange={(value) => setKind(value as ReportsExportRetrieveReport)}
            data={KINDS.map((value) => ({ value, label: t(`reports.kinds.${value}`) }))}
          />
        </Box>
        <SegmentedControl
          value={query.period}
          onChange={(value) => {
            const period = value as ReportPeriodEnum
            setQuery({ period, date: shiftPeriod(query.date, period, 0) })
          }}
          data={[
            { value: 'month', label: t('reports.month') },
            { value: 'year', label: t('reports.wholeYear') },
          ]}
        />
        <Group gap={4} wrap="nowrap">
          <ActionIcon
            variant="subtle"
            aria-label={t('reports.previous')}
            onClick={() => setQuery({ ...query, date: shiftPeriod(query.date, query.period, -1) })}
          >
            <IconChevronLeft size={16} />
          </ActionIcon>
          <Text fw={600} tt="capitalize" miw={130} ta="center">
            {label}
          </Text>
          <ActionIcon
            variant="subtle"
            aria-label={t('reports.next')}
            disabled={dayjs(shiftPeriod(query.date, query.period, 1)).isAfter(today())}
            onClick={() => setQuery({ ...query, date: shiftPeriod(query.date, query.period, 1) })}
          >
            <IconChevronRight size={16} />
          </ActionIcon>
        </Group>
      </Group>
      {kind === 'people' && <PeopleReport query={query} onQuery={setQuery} />}
      {kind === 'services' && <ServicesReport query={query} onQuery={setQuery} />}
      {kind === 'payments' && <PaymentsReport query={query} onQuery={setQuery} />}
      {kind === 'sources' && <SourcesReport query={query} />}
    </Stack>
  )
}

const keep = { query: { placeholderData: keepPreviousData } }

function PeopleReport({ query, onQuery }: ReportProps) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const report = useReportsPeopleRetrieve(query, keep)
  const earnings = me.permissions.includes('view_all_earnings')
  if (!report.data) return <Waiting failed={report.isError} />
  const { rows, total } = report.data
  const revenues = rows.map((row) => row.revenue)
  return (
    <ReportTable
      head={[
        t('reports.people.person'),
        t('reports.people.visits'),
        t('reports.people.services'),
        t('reports.people.revenue'),
        t('reports.people.average'),
        ...(earnings ? [t('reports.people.commission')] : []),
        t('reports.people.noShows'),
      ]}
      empty={rows.length === 0 && <EmptyReport kind="people" query={query} onQuery={onQuery} />}
      note={t('reports.people.note')}
    >
      {rows.map((row) => (
        <Table.Tr key={row.staff_member}>
          <Table.Td>{row.name}</Table.Td>
          <Num>{row.visits}</Num>
          <Num>{row.services}</Num>
          <Bar value={row.revenue} values={revenues} />
          <Num>{formatMoney(row.average)}</Num>
          {earnings && <Num>{formatMoney(row.commission ?? '0')}</Num>}
          <Num>{row.no_shows}</Num>
        </Table.Tr>
      ))}
      <Table.Tr fw={700} bg="gray.0">
        <Table.Td>{t('reports.total')}</Table.Td>
        <Num>{total.visits}</Num>
        <Num>{total.services}</Num>
        <Num>{formatMoney(total.revenue)}</Num>
        <Num>{formatMoney(total.average)}</Num>
        {earnings && <Num>{formatMoney(total.commission ?? '0')}</Num>}
        <Num>{total.no_shows}</Num>
      </Table.Tr>
    </ReportTable>
  )
}

function ServicesReport({ query, onQuery }: ReportProps) {
  const { t } = useTranslation()
  const report = useReportsServicesRetrieve(query, keep)
  const [folded, setFolded] = useState<ReadonlySet<number | null>>(new Set())
  if (!report.data) return <Waiting failed={report.isError} />
  const { rows, categories, total, add_ons: addOns, add_ons_total: addOnsTotal } = report.data
  const lines = serviceLines(rows, categories, folded)
  const revenues = [...lines.map((line) => line.row.revenue), ...addOns.map((row) => row.revenue)]
  const toggle = (category: number | null) =>
    setFolded((current) => {
      const next = new Set(current)
      if (next.has(category)) next.delete(category)
      else next.add(category)
      return next
    })
  return (
    <ReportTable
      head={[
        t('reports.services.category'),
        t('reports.services.service'),
        t('reports.services.count'),
        t('reports.services.revenue'),
        t('reports.services.average'),
        t('reports.services.discounts'),
      ]}
      empty={rows.length === 0 && <EmptyReport kind="services" query={query} onQuery={onQuery} />}
      note={t('reports.services.note')}
    >
      {lines.map((line) => (
        <Table.Tr
          key={line.kind === 'category' ? `c${line.row.category}` : `s${line.row.service}`}
          fw={line.kind === 'category' ? 600 : undefined}
        >
          <Table.Td>
            {(line.kind === 'category' || line.first) && (
              <UnstyledButton onClick={() => toggle(line.row.category)}>
                <Text size="sm" fw={600} c="teal.8">
                  {line.row.category_name || t('reports.services.noCategory')}
                </Text>
              </UnstyledButton>
            )}
          </Table.Td>
          <Table.Td>
            {line.kind === 'category'
              ? t('reports.services.folded', {
                  count: rows.filter((row) => row.category === line.row.category).length,
                })
              : line.row.name}
          </Table.Td>
          <Num>{line.row.count}</Num>
          <Bar value={line.row.revenue} values={revenues} />
          <Num>{formatMoney(line.row.average)}</Num>
          <Num>{formatMoney(line.row.discounts)}</Num>
        </Table.Tr>
      ))}
      <Table.Tr fw={700} bg="gray.0">
        <Table.Td colSpan={2}>
          {t(addOns.length > 0 ? 'reports.services.servicesTotal' : 'reports.total')}
        </Table.Td>
        <Num>{total.count}</Num>
        <Num>{formatMoney(total.revenue)}</Num>
        <Num>{formatMoney(total.average)}</Num>
        <Num>{formatMoney(total.discounts)}</Num>
      </Table.Tr>
      {addOns.map((row, index) => (
        <Table.Tr key={`a${row.add_on}`}>
          <Table.Td>
            {index === 0 && (
              <Text size="sm" fw={600}>
                {t('reports.services.addOns')}
              </Text>
            )}
          </Table.Td>
          <Table.Td>{row.name}</Table.Td>
          <Num>{row.count}</Num>
          <Bar value={row.revenue} values={revenues} />
          <Num>{formatMoney(row.average)}</Num>
          <Num>{formatMoney(row.discounts)}</Num>
        </Table.Tr>
      ))}
      {addOns.length > 0 && (
        <>
          <Table.Tr fw={700} bg="gray.0">
            <Table.Td colSpan={2}>{t('reports.services.addOnsTotal')}</Table.Td>
            <Num>{addOnsTotal.count}</Num>
            <Num>{formatMoney(addOnsTotal.revenue)}</Num>
            <Num>{formatMoney(addOnsTotal.average)}</Num>
            <Num>{formatMoney(addOnsTotal.discounts)}</Num>
          </Table.Tr>
          {/* Add-ons are not services, so their numbers are not added up. */}
          <Table.Tr fw={700} bg="gray.1">
            <Table.Td colSpan={3}>{t('reports.total')}</Table.Td>
            <Num>{formatMoney(report.data.revenue)}</Num>
            <Table.Td />
            <Num>
              {formatMoney(fromCents(toCents(total.discounts) + toCents(addOnsTotal.discounts)))}
            </Num>
          </Table.Tr>
        </>
      )}
    </ReportTable>
  )
}

function PaymentsReport({ query, onQuery }: ReportProps) {
  const { t } = useTranslation()
  const report = useReportsPaymentsRetrieve(query, keep)
  if (!report.data) return <Waiting failed={report.isError} />
  const data = report.data
  const rateLabel = (rate: string) =>
    rate === 'voucher'
      ? t('reports.payments.voucherSales')
      : rate === ''
        ? t('reports.payments.noRate')
        : t('reports.payments.vat', { rate })
  const line = (
    key: string,
    name: string,
    row: (typeof data)['revenue'],
    props: { fw?: number; bg?: string } = {},
  ) => (
    <Table.Tr key={key} {...props}>
      <Table.Td>{name}</Table.Td>
      <Num>{formatMoney(row.total)}</Num>
      {data.rates.map((rate) => (
        <Num key={rate}>{formatMoney(row.by_rate[rate] ?? '0')}</Num>
      ))}
    </Table.Tr>
  )
  return (
    <ReportTable
      head={[
        t('reports.payments.method'),
        t('reports.payments.total'),
        ...data.rates.map(rateLabel),
      ]}
      empty={
        data.methods.length === 0 &&
        Number(data.vouchers_used.total) === 0 &&
        Number(data.packages_used.total) === 0 && (
          <EmptyReport kind="payments" query={query} onQuery={onQuery} />
        )
      }
      note={t('reports.payments.note')}
    >
      {data.methods.map((row) =>
        line(row.method, t(`checkout.methods.${row.method as SaleMethodEnum}`), row),
      )}
      {line('revenue', t('reports.payments.revenue'), data.revenue, { fw: 700, bg: 'gray.0' })}
      {line('used', t('reports.payments.vouchersUsed'), data.vouchers_used)}
      {line('packages', t('reports.payments.packagesUsed'), data.packages_used)}
      <Table.Tr>
        <Table.Td>
          {t('reports.payments.vouchersSold', { count: data.vouchers_sold_count })}
        </Table.Td>
        <Num>{formatMoney(data.vouchers_sold)}</Num>
        {data.rates.map((rate) => (
          <Num key={rate}>–</Num>
        ))}
      </Table.Tr>
    </ReportTable>
  )
}

/** Who booked the visits: the salon or the clients themselves (ONL-11). */
function SourcesReport({ query }: { query: Query }) {
  const { t } = useTranslation()
  const report = useReportsSourcesRetrieve(query, keep)
  if (!report.data) return <Waiting failed={report.isError} />
  const { rows, total } = report.data
  const numbers = (row: SourceTotal) => (
    <>
      <Num>{row.visits}</Num>
      <Num>{total.visits > 0 ? formatPercent((row.visits / total.visits) * 100) : '–'}</Num>
      <Num>{row.completed}</Num>
      <Num>{row.cancelled}</Num>
      <Num>{row.no_shows}</Num>
    </>
  )
  return (
    <ReportTable
      head={[
        t('reports.sources.source'),
        t('reports.sources.visits'),
        t('reports.sources.share'),
        t('reports.sources.completed'),
        t('reports.sources.cancelled'),
        t('reports.sources.noShows'),
      ]}
      empty={
        total.visits === 0 && (
          <Paper withBorder p={{ base: 'md', sm: 'xl' }}>
            <Text c="dimmed" ta="center">
              {t('reports.sources.empty')}
            </Text>
          </Paper>
        )
      }
      note={t('reports.sources.note')}
    >
      {rows.map((row) => (
        <Table.Tr key={row.source}>
          <Table.Td>{t(`reports.sources.kinds.${row.source}`)}</Table.Td>
          {numbers(row)}
        </Table.Tr>
      ))}
      <Table.Tr fw={700} bg="gray.0">
        <Table.Td>{t('reports.total')}</Table.Td>
        {numbers(total)}
      </Table.Tr>
    </ReportTable>
  )
}

/** A period without data: says so, and leads to the last month that has some (UX-5). */
function EmptyReport({
  kind,
  query,
  onQuery,
}: ReportProps & { kind: ReportsExportRetrieveReport }) {
  const { t } = useTranslation()
  const last = useReportsLastMonthRetrieve({ report: kind })
  const month = last.data?.month
  // Without the last month in the period shown: that link would lead nowhere new.
  const other =
    month && shiftPeriod(month, query.period, 0) !== shiftPeriod(query.date, query.period, 0)
  return (
    <Paper withBorder p={{ base: 'md', sm: 'xl' }}>
      <Stack align="center" gap="sm">
        <Text c="dimmed">{t('reports.empty')}</Text>
        {other && (
          <Button
            variant="default"
            // The text takes two lines on a phone.
            h="auto"
            mih={36}
            py={6}
            maw="100%"
            styles={{ label: { whiteSpace: 'normal', lineHeight: 1.3 } }}
            onClick={() => onQuery({ period: 'month', date: month })}
          >
            {t('reports.lastMonth', { month: formatMonth(month.slice(0, 7)) })}
          </Button>
        )}
      </Stack>
    </Paper>
  )
}

/** ``empty``: shown instead of the table when the period has no data. */
type ReportTableProps = { head: string[]; empty: ReactNode; note: string; children: ReactNode }

function ReportTable({ head, empty, note, children }: ReportTableProps) {
  if (empty) return empty
  return (
    <Stack gap="xs">
      <Table.ScrollContainer minWidth={720}>
        <Table withTableBorder verticalSpacing="sm" highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              {head.map((title, index) => (
                <Table.Th key={title} ta={index === 0 ? 'left' : 'right'}>
                  {title}
                </Table.Th>
              ))}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>{children}</Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      <Text size="xs" c="dimmed">
        {note}
      </Text>
    </Stack>
  )
}

function Num({ children }: { children: ReactNode }) {
  return (
    <Table.Td ta="right" style={{ whiteSpace: 'nowrap' }}>
      {children}
    </Table.Td>
  )
}

/** The revenue with a bar for its share of the largest value, as in the mockup. */
function Bar({ value, values }: { value: string; values: readonly string[] }) {
  return (
    <Table.Td ta="right" style={{ whiteSpace: 'nowrap' }}>
      <Group gap="xs" justify="flex-end" wrap="nowrap">
        <Box w={80} h={6} bg="gray.1" style={{ borderRadius: 3 }} visibleFrom="sm">
          <Box h={6} w={`${share(value, values)}%`} bg="teal.6" style={{ borderRadius: 3 }} />
        </Box>
        {formatMoney(value)}
      </Group>
    </Table.Td>
  )
}

function Waiting({ failed }: { failed: boolean }) {
  const { t } = useTranslation()
  return failed ? (
    <Alert color="red">{t('reports.loadFailed')}</Alert>
  ) : (
    <Center py="xl">
      <Loader />
    </Center>
  )
}
